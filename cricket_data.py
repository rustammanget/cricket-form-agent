# ============================================================
# Cricket data layer (Highlightly Cricket API), version 2
# Only data and arithmetic live here: no AI model, no screen.
# ============================================================
#
# Colab Secret needed (key icon, notebook access ON): HIGHLIGHTLY_API_KEY
#
# Quick tests in a Colab cell (a mistyped command is refused and spends no calls):
#   %run cricket_data.py teams Pakistan vs India            (10 standard games each: about 5 calls the first time)
#   %run cricket_data.py teams Sri Lanka vs New Zealand 5   (last five games each: about 3 calls)
#   %run cricket_data.py players Babar Azam vs Virat Kohli  (about 4 calls the first time)
#   %run cricket_data.py players Shaheen Afridi (Pakistan) vs Jasprit Bumrah   (a team in brackets narrows the search)
#   %run cricket_data.py probe Pakistan                     (2 calls: checks the match-history route)
#   %run cricket_data.py probe_player Babar Azam            (2 calls: looks at the player data)
#   %run cricket_data.py probe_player_structure Babar Azam  (0 calls if saved: formats, years, field names)
#   %run cricket_data.py probe_bowling Jasprit Bumrah       (0 calls if saved: raw bowling numbers and our arithmetic)
#   a player's country can be added in brackets to tell namesakes apart:
#   %run cricket_data.py players Shahid Afridi (Pakistan) vs Jasprit Bumrah
# ============================================================

import json
import math
import re
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timezone

import requests

VERSION = "2026-12-15 exact economy match + learned overs"   # printed at every start: shows which file is running
BASE = "https://cricket.highlightly.net"
CACHE_FILE = "cricket_cache.json"

# How long a saved answer stays valid. None = keep for ever.
TTL_SECONDS = {
    "/teams": None,                # a team id never changes
    "/last-five-games": 6 * 3600,  # form changes only when a match finishes
    "/head-2-head": 24 * 3600,
    "/matches": 3 * 3600,
    "/players": 24 * 3600,         # the API refreshes players once a day
}
DEFAULT_TTL = 3600

# When the quota is finished we do NOT stay blocked for ever. We wait only until
# the API's own reset hint (if it sends one), otherwise PROBE_MINUTES, and then
# try again. A new day therefore always brings the app back by itself.
PROBE_MINUTES = 30

DEFAULT_GAMES = 10             # standard games per team (5 uses the cheaper last-five route)
MAX_PAGES = 3                 # pages of 100 matches we will read per request
SEASON_OFFSETS = (0, -1)      # this year, then last year (if more games are needed)

# Events we leave out of the "standard" counts (national-team form).
EXCLUDED_EVENTS = re.compile(r"\b(sixes|t10|the hundred|legends|masters|exhibition)\b", re.I)

# Team ids already seen in real API output (saves one lookup call each).
KNOWN_TEAMS = {
    "pakistan": {"id": "387", "name": "Pakistan", "abbreviation": "PAK"},
    "india": {"id": "352", "name": "India", "abbreviation": "IND"},
    "sri lanka": {"id": "422", "name": "Sri Lanka", "abbreviation": "SL"},
}

_lock = threading.RLock()     # Gradio may run several requests at the same time
_key = None
_remaining = None             # quota left, read from the API's own response header
_limit = None
_calls = 0                    # attempts made to the API in this session
_blocked_until = None         # time (epoch) until which we do not try the API
_cache = {}
_learned = {"cricket": 0, "decimal": 0}   # how earlier players showed the API writes overs


def _today():
    return datetime.now(timezone.utc).date()


# ------------------------------------------------------------
# The only door to the API: counted, cached, quota-aware, thread-safe
# ------------------------------------------------------------
def configure(api_key):
    global _key
    _key = (api_key or "").strip()


def load_cache():
    global _cache, _learned
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            _cache = json.load(f)
    except Exception:
        _cache = {}
    saved = _cache.get("__overs_votes__")
    _learned = ({"cricket": int(saved.get("cricket", 0)), "decimal": int(saved.get("decimal", 0))}
                if isinstance(saved, dict) else {"cricket": 0, "decimal": 0})


def _save_cache():
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(_cache, f)
    except Exception:
        pass


def reset_state(cache_file=None, keep_cache=False):
    """For tests: start from a clean state."""
    global CACHE_FILE, _remaining, _limit, _calls, _blocked_until, _cache, _learned
    _learned = {"cricket": 0, "decimal": 0}
    if cache_file:
        CACHE_FILE = cache_file
    _remaining = _limit = _blocked_until = None
    _calls = 0
    if keep_cache:
        load_cache()
    else:
        _cache = {}


def _cache_key(path, params):
    return path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))


def _ttl(path):
    if path in TTL_SECONDS:
        return TTL_SECONDS[path]
    if path.startswith("/players/"):
        return 24 * 3600            # the API refreshes player data once a day
    if path.startswith("/teams/"):
        return None
    return DEFAULT_TTL


def _cache_entry(path, params):
    entry = _cache.get(_cache_key(path, params))
    if not entry:
        return None
    ttl = entry["ttl"] if "ttl" in entry else _ttl(path)
    if ttl is not None and time.time() - entry["t"] > ttl:
        return None
    return entry


def _cached(path, params):
    return _cache_entry(path, params) is not None


def quota():
    wait = None
    if _blocked_until and time.time() < _blocked_until:
        wait = int((_blocked_until - time.time()) / 60) + 1
    return {"remaining": _remaining, "limit": _limit, "calls_this_session": _calls,
            "blocked_for_minutes": wait}


def _reset_seconds(headers):
    """How long until the quota resets, if the API tells us."""
    for name in ("retry-after", "x-ratelimit-requests-reset", "x-ratelimit-reset"):
        v = headers.get(name)
        if v is None:
            continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if x > 1e9:              # looks like a clock time, not a duration
            x -= time.time()
        if x > 0:
            return min(max(x, 60), 24 * 3600)
    return None


def _call(path, **params):
    """Returns (body, error_or_None, fetched_at). Saved answers cost nothing."""
    global _remaining, _limit, _calls, _blocked_until
    with _lock:
        entry = _cache_entry(path, params)
        if entry is not None:
            return entry["body"], None, entry["t"]
        if not _key:
            return None, {"error": "API key is missing"}, None
        now = time.time()
        if _blocked_until and now < _blocked_until:
            mins = int((_blocked_until - now) / 60) + 1
            return None, {"error": f"the API quota is finished; the next try is in about {mins} minute(s)",
                          "retry_in_minutes": mins}, None
        _calls += 1
        try:
            r = requests.get(BASE + path, params=params,
                             headers={"x-rapidapi-key": _key}, timeout=30)
        except Exception as e:
            return None, {"error": f"network problem: {e}"}, None

        left, total = r.headers.get("x-ratelimit-requests-remaining"), r.headers.get("x-ratelimit-requests-limit")
        if left is not None and str(left).isdigit():
            _remaining = int(left)
        if total is not None and str(total).isdigit():
            _limit = int(total)

        if r.status_code == 429:
            _remaining = 0
            _blocked_until = time.time() + (_reset_seconds(r.headers) or PROBE_MINUTES * 60)
            return None, {"error": "the daily API quota is finished", "status_code": 429}, None
        if r.status_code != 200:
            reasons = {401: "the API key is wrong", 403: "the key is not allowed for this data", 404: "not found"}
            detail = ""
            try:
                detail = " (" + str(r.json())[:160] + ")"
            except Exception:
                pass
            return None, {"error": reasons.get(r.status_code, f"the service returned code {r.status_code}") + detail,
                          "status_code": r.status_code}, None

        body = r.json()
        t = time.time()
        entry = {"t": t, "body": body}
        if path in ("/teams", "/players") and isinstance(body, dict) and body.get("data") == []:
            entry["ttl"] = 3600          # a lookup that found nothing: do not keep it for ever
        _cache[_cache_key(path, params)] = entry
        _save_cache()
        if _remaining == 0:      # that was the last request of the quota
            _blocked_until = t + (_reset_seconds(r.headers) or PROBE_MINUTES * 60)
        else:
            _blocked_until = None
        return body, None, t


# ------------------------------------------------------------
# Team names -> ids
# ------------------------------------------------------------
def _team_lookup_params(q):
    return {"abbreviation": q.upper()} if (len(q) <= 3 and q.isalpha()) else {"name": q}


def team_kind(name):
    low = (name or "").lower()
    if "women" in low:
        return "women's team"
    if re.search(r"\bu-?19\b|under[- ]?19", low):
        return "under-19 team"
    if re.search(r"\b(u-?\d\d|under[- ]?\d\d)\b", low):
        return "youth team"
    if low.endswith(" a") or " a team" in low:
        return "A team"
    return "senior men's team"


def resolve_team(name):
    """{'team': {...}} or {'ambiguous': [...]} or {'error': ...}"""
    q = (name or "").strip()
    if not q:
        return {"error": "team name is empty"}
    if "_" in q:
        return {"error": f"'{q}' does not look like a team name"}      # for example a mistyped command: no call is spent
    low = q.lower()
    if low in KNOWN_TEAMS:
        return {"team": KNOWN_TEAMS[low]}
    for t in KNOWN_TEAMS.values():
        if q.upper() == t["abbreviation"]:
            return {"team": t}

    body, err, _ = _call("/teams", **_team_lookup_params(q))
    if err:
        return err
    items = body.get("data", [])
    if not items:
        return {"error": f"team not found: {q}"}
    exact = [t for t in items
             if t.get("name", "").lower() == low or t.get("abbreviation", "").upper() == q.upper()]
    if len(exact) == 1:
        return {"team": exact[0]}
    return {"ambiguous": [{"id": t["id"], "name": t["name"], "abbreviation": t.get("abbreviation"),
                           "kind": team_kind(t["name"])} for t in items[:8]],
            "message": "several teams match; ask the user which one they mean"}


# ------------------------------------------------------------
# Reading the results (arithmetic is done here, never by the model)
# ------------------------------------------------------------
def parse_result(report, team_name):
    """W / L / D (draw) / T (tie) / NR (no result) / ? for one team."""
    r = (report or "").strip()
    if not r:
        return "?"
    low, me = r.lower(), team_name.lower()
    if "super over" in low:
        m = re.search(r"([^()]+?) won the super over", r, re.I)
        if m:
            return "W" if me in m.group(1).lower() else "L"
    if "drawn" in low or re.search(r"\bdraw\b", low):
        return "D"
    if "tied" in low or re.search(r"\btie\b", low):
        return "T"
    if "no result" in low or "abandoned" in low:
        return "NR"
    m = re.match(r"(.+?) won\b", r, re.I)
    if m:
        return "W" if m.group(1).strip().lower() == me else "L"
    return "?"


def _excluded(g):
    """(True, reason) for events we keep out of the standard counts. The data
    labels Sixes matches TEST, ODI or T20 at random, so we go by the league name."""
    league = ((g.get("league") or {}).get("name")) or ""
    m = EXCLUDED_EVENTS.search(league)
    if not m:
        return False, None
    word = m.group(1).lower()
    return True, "Sixes (6-a-side)" if word == "sixes" else f"non-standard event ({word})"


def _label_doubtful(g, fmt):
    """A TEST must run over several days, and an ODI or T20 over one day."""
    day = g.get("dayType") or (g.get("league") or {}).get("dayType")
    start, end = (g.get("startDate") or "")[:10], (g.get("endDate") or "")[:10]
    if day:
        multi = day == "MULTI"
    elif start and end:
        multi = end > start
    else:
        return False
    if fmt == "TEST":
        return not multi
    if fmt in ("ODI", "T20"):
        return multi
    return False


def _start_key(g):
    return g.get("startTime") or g.get("startDate") or ""


def _simplify(g, team_name):
    lg = g.get("league") or {}
    st = g.get("state") or {}
    sc = st.get("teams") or {}
    home = (g.get("homeTeam") or {}).get("name")
    away = (g.get("awayTeam") or {}).get("name")
    fmt = g.get("format") or lg.get("format")
    excluded, reason = _excluded(g)
    return {
        "id": g.get("id"),
        "start": _start_key(g),
        "date": (g.get("startDate") or "")[:10],
        "format": fmt,
        "league": lg.get("name"),
        "home": home, "away": away,
        "opponent": away if home and home.lower() == team_name.lower() else home,
        "report": st.get("report"),
        "status": st.get("description"),
        "home_score": (sc.get("home") or {}).get("score"),
        "away_score": (sc.get("away") or {}).get("score"),
        "excluded": excluded, "excluded_reason": reason,
        "label_doubtful": _label_doubtful(g, fmt),
        "result": parse_result(st.get("report"), team_name),
    }


def _age_minutes(t):
    return None if t is None else int((time.time() - t) / 60)


def _stamp(t):
    return None if t is None else datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _build_form(team, raw, source, fetched_at, requested=5):
    games = sorted((_simplify(g, team["name"]) for g in raw), key=lambda x: x["start"], reverse=True)
    standard = [g for g in games if not g["excluded"]]
    latest = games[0]["date"] if games else None
    days = None
    if latest:
        try:
            days = (_today() - datetime.strptime(latest, "%Y-%m-%d").date()).days
        except ValueError:
            pass
    return {
        "team": team["name"], "team_id": team["id"], "team_kind": team_kind(team["name"]),
        "source": source, "requested": requested,
        "fetched_at_utc": _stamp(fetched_at), "age_minutes": _age_minutes(fetched_at),
        "form_all": "".join(g["result"] for g in games),
        "form_standard": "".join(g["result"] for g in standard),
        "counts_standard": dict(Counter(g["result"] for g in standard)),
        "counts_all": dict(Counter(g["result"] for g in games)),
        "formats_standard": dict(Counter(g["format"] for g in standard)),
        "standard_games": len(standard), "excluded_games": len(games) - len(standard),
        "doubtful_labels": sum(1 for g in games if g["label_doubtful"]),
        "latest_date": latest, "days_since_latest": days,
        "games": games,
        "notes": ["the format label in the data is not always right"],
    }


def team_form(team):
    """The last five finished games (1 call)."""
    body, err, t = _call("/last-five-games", teamId=team["id"])
    if err:
        return err
    items = body if isinstance(body, list) else body.get("data", [])
    f = _build_form(team, items, "last five games", t, requested=5)
    f["notes"].append("only the last five finished games: a small sample")
    return f


# ---- longer history through the match list (home and away games separately) ----
def _matches_params(side, tid, season, offset=0):
    return {side: tid, "season": season, "limit": 100, "offset": offset}


def _fetch_matches(side, tid, season):
    items, offset, t = [], 0, None
    for _ in range(MAX_PAGES):
        body, err, t = _call("/matches", **_matches_params(side, tid, season, offset))
        if err:
            return None, err, None
        data = body.get("data", []) if isinstance(body, dict) else []
        items += data
        total = (body.get("pagination") or {}).get("totalCount", len(items)) if isinstance(body, dict) else len(items)
        offset += 100
        if not data or offset >= total:
            break
    return items, None, t


def team_history(team, count=10):
    """The last `count` standard finished games. Costs 2 calls per season read
    (home games and away games are separate requests)."""
    pool, oldest_fetch = {}, None
    for off in SEASON_OFFSETS:
        season = _today().year + off
        for side in ("homeTeamId", "awayTeamId"):
            items, err, t = _fetch_matches(side, team["id"], season)
            if err:
                return err
            oldest_fetch = t if oldest_fetch is None else min(oldest_fetch, t)
            for g in items:
                key = g.get("id") or (g.get("startDate"), (g.get("homeTeam") or {}).get("id"))
                pool[key] = g
        finished = [g for g in pool.values() if (g.get("state") or {}).get("description") == "Finished"]
        if sum(1 for g in finished if not _excluded(g)[0]) >= count:
            break
    finished.sort(key=_start_key, reverse=True)
    chosen, standard = [], 0
    for g in finished:                      # newest first, until we have `count` standard games
        chosen.append(g)
        if not _excluded(g)[0]:
            standard += 1
            if standard >= count:
                break
    f = _build_form(team, chosen, f"match history (last {count} standard games asked)", oldest_fetch, requested=count)
    if standard < count:
        f["notes"].append(f"only {standard} standard game(s) found in the seasons read")
    return f


def team_games(team, count=DEFAULT_GAMES):
    """Last five games when count <= 5, otherwise longer history. If the history
    route fails, fall back to the last five and say so."""
    if count <= 5:
        return team_form(team)
    f = team_history(team, count)
    if "error" not in f:
        return f
    fallback = team_form(team)
    if "error" not in fallback:
        fallback["notes"].append(f"longer history was not available ({f['error']}); showing the last five")
    return fallback


def head_to_head(team_a, team_b):
    body, err, t = _call("/head-2-head", teamIdOne=team_a["id"], teamIdTwo=team_b["id"])
    if err:
        return err
    items = body if isinstance(body, list) else body.get("data", [])
    games = sorted((_simplify(g, team_a["name"]) for g in items), key=lambda x: x["start"], reverse=True)

    def tally(subset):
        c = Counter(g["result"] for g in subset)
        return {team_a["name"]: c["W"], team_b["name"]: c["L"], "draws": c["D"],
                "ties": c["T"], "other": c["NR"] + c["?"]}

    standard = [g for g in games if not g["excluded"]]
    notes = []
    if len(standard) != len(games):
        notes.append(f"{len(games) - len(standard)} of these {len(games)} meetings were not standard "
                     "matches (for example Hong Kong Sixes); the standard tally leaves them out")
    return {
        "teams": [team_a["name"], team_b["name"]],
        "fetched_at_utc": _stamp(t), "age_minutes": _age_minutes(t),
        "meetings": len(games),
        "dates": [games[-1]["date"], games[0]["date"]] if games else [],
        "tally_all": tally(games), "tally_standard": tally(standard),
        "standard_meetings": len(standard),
        "formats_standard": dict(Counter(g["format"] for g in standard)),
        "games": games, "notes": notes,
    }


# ------------------------------------------------------------
# Warnings with real numbers, the whole preview, and its cost
# ------------------------------------------------------------
def _formats_text(d):
    return ", ".join(f"{k}×{v}" for k, v in sorted(d.items(), key=lambda kv: -kv[1])) or "none"


def build_warnings(forms, h2h):
    w = []
    for f in forms:
        if f["team_kind"] != "senior men's team":
            w.append(f"{f['team']} looks like a {f['team_kind']}, not the senior men's team (guessed from the name).")
        n, req, ex = f["standard_games"], f["requested"], f["excluded_games"]
        if n < req:
            msg = f"{f['team']}: only {n} standard game(s) in the sample"
            if ex:
                msg += f" ({ex} left out, for example Sixes)"
            w.append(msg + ".")
        elif ex:
            w.append(f"{f['team']}: {n} standard games used; {ex} other game(s) (for example Sixes) left out.")
        if f["days_since_latest"] is not None and f["days_since_latest"] > 14:
            w.append(f"{f['team']}'s latest game was {f['days_since_latest']} days ago ({f['latest_date']}).")
        if f["doubtful_labels"]:
            w.append(f"{f['team']}: {f['doubtful_labels']} game(s) have a doubtful format label.")
    fa, fb = forms[0]["formats_standard"], forms[1]["formats_standard"]
    if fa != fb:
        w.append(f"Formats differ: {forms[0]['team']} {_formats_text(fa)}; {forms[1]['team']} {_formats_text(fb)}.")
    hf = h2h.get("formats_standard") or {}
    if hf:
        top, n = max(hf.items(), key=lambda kv: kv[1])
        shares = [(f["team"], f["formats_standard"].get(top, 0), f["standard_games"]) for f in forms]
        if any(tot and cnt * 2 < tot for _, cnt, tot in shares):
            parts = " and ".join(f"{cnt} of {tot} of {team}'s" for team, cnt, tot in shares)
            w.append(f"Most standard head-to-head meetings ({n} of {h2h['standard_meetings']}) were {top}, "
                     f"but only {parts} recent standard games were {top}.")
    return w


def estimate_team_preview_cost(name_a, name_b, games=DEFAULT_GAMES):
    """How many NEW API calls a preview would use (saved answers cost 0)."""
    cost, ids = 0, []
    for n in (name_a, name_b):
        low = n.strip().lower()
        tid = KNOWN_TEAMS.get(low, {}).get("id")
        if tid is None:
            cost += 0 if _cached("/teams", _team_lookup_params(n.strip())) else 1
            cost += 1 if games <= 5 else 2
            continue
        ids.append(tid)
        if games <= 5:
            cost += 0 if _cached("/last-five-games", {"teamId": tid}) else 1
        else:
            season = _today().year
            for side in ("homeTeamId", "awayTeamId"):
                cost += 0 if _cached("/matches", _matches_params(side, tid, season)) else 1
    if len(ids) == 2:
        cost += 0 if _cached("/head-2-head", {"teamIdOne": ids[0], "teamIdTwo": ids[1]}) else 1
    else:
        cost += 1
    return cost


def compare_teams(name_a, name_b, games=DEFAULT_GAMES):
    ra = resolve_team(name_a)
    if "team" not in ra:
        return {"problem_with": name_a, **ra}       # stop here: nothing is spent on the second team
    rb = resolve_team(name_b)
    if "team" not in rb:
        return {"problem_with": name_b, **rb}
    a, b = ra["team"], rb["team"]
    if a["id"] == b["id"]:
        return {"error": "please give two different teams"}
    fa, fb = team_games(a, games), team_games(b, games)
    h2h = head_to_head(a, b)
    for r in (fa, fb, h2h):
        if "error" in r:
            return r
    return {"form": [fa, fb], "head_to_head": h2h, "warnings": build_warnings([fa, fb], h2h),
            "quota": quota(),
            "caution": "A form comparison from recent results, not a prediction of the match."}


def print_preview(res):
    if "problem_with" in res and "ambiguous" in res:
        print(f"Could not tell which team '{res['problem_with']}' is. Candidates:")
        for i, t in enumerate(res["ambiguous"], 1):
            print(f"  {i}. {t['name']} ({t.get('abbreviation')}) | {t.get('kind')}")
        print("\nRun again with the exact name or the short code (for example PAK).")
        return
    if "form" not in res:
        print(res)
        return
    for f in res["form"]:
        print(f"\n{f['team']} ({f['source']}, data age {f['age_minutes']} min)")
        print(f"  form newest first, all: {f['form_all']} | standard only: {f['form_standard']} | {f['counts_standard']}")
        for g in f["games"]:
            tag = f" [{g['excluded_reason']}]" if g["excluded"] else ""
            odd = " [label doubtful]" if g["label_doubtful"] else ""
            print(f"  {g['date']} {str(g['format']):5} {g['result']}  vs {g['opponent']} | {g['league']}{tag}{odd}")
    h = res["head_to_head"]
    print(f"\nHead to head: {h['meetings']} meetings {h['dates']} (data age {h['age_minutes']} min)")
    print("  all:      ", h["tally_all"])
    print("  standard: ", h["tally_standard"], f"({h['standard_meetings']} matches, {_formats_text(h['formats_standard'])})")
    print("\nWarnings:")
    for w in res["warnings"]:
        print("  -", w)
    print("\nquota:", res["quota"])
    print(res["caution"])


# ------------------------------------------------------------
# Players: the API gives yearly totals per format (not single innings)
# ------------------------------------------------------------
PLAYER_YEARS = 2          # this year and last year
INTERNATIONAL_FORMATS = ("Tests", "ODIs", "T20Is", "Test", "ODI", "T20I")
_BAT_KEYS = ("Matches", "Innings", "Runs", "Fours", "Sixes", "Fifties", "Hundreds",
             "Balls Faced", "Ducks", "Not Outs")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _stats(entry):
    """[{'value': 4, 'displayName': 'Matches'}, ...] -> {'Matches': 4, ...}"""
    return {s.get("displayName"): s.get("value") for s in (entry.get("statistics") or [])}


def _parse_high_score(v):
    """'97*' -> (97, True), 90 -> (90, False)"""
    if v is None:
        return None
    text = str(v).strip()
    not_out = text.endswith("*")
    n = _num(text.rstrip("*"))
    return None if n is None else (int(n), not_out)


def aggregate_batting(entries):
    """Totals over several years. Average and strike rate are worked out from the
    totals (runs / dismissals, runs / balls), never as an average of yearly averages."""
    tot = {k: 0.0 for k in _BAT_KEYS}
    best = None
    for e in entries:
        st = _stats(e)
        for k in _BAT_KEYS:
            v = _num(st.get(k))
            if v is not None:
                tot[k] += v
        hs = _parse_high_score(st.get("High Score"))
        if hs and (best is None or hs[0] > best[0]):
            best = hs
    runs, balls = tot["Runs"], tot["Balls Faced"]
    dismissals = tot["Innings"] - tot["Not Outs"]
    return {
        "matches": int(tot["Matches"]), "innings": int(tot["Innings"]), "not_outs": int(tot["Not Outs"]),
        "runs": int(runs), "balls_faced": int(balls), "fours": int(tot["Fours"]), "sixes": int(tot["Sixes"]),
        "fifties": int(tot["Fifties"]), "hundreds": int(tot["Hundreds"]), "ducks": int(tot["Ducks"]),
        "high_score": None if best is None else f"{best[0]}{'*' if best[1] else ''}",
        "average": round(runs / dismissals, 2) if dismissals > 0 else None,
        "strike_rate": round(runs / balls * 100, 2) if balls > 0 else None,
    }


def _bowled(entry):
    """A bowling entry for a year in which he did not bowl holds only Season and Matches."""
    return (_num(_stats(entry).get("Innings")) or 0) > 0


def _overs_to_balls(overs, notation):
    o = _num(overs)
    if o is None or o < 0:
        return None
    if notation == "cricket":                  # 15.3 means 15 overs and 3 balls
        whole = int(o)
        extra = round((o - whole) * 10)
        return None if extra > 5 else whole * 6 + extra
    return round(o * 6)                        # decimal overs: 15.5 means 15 and a half overs


def _economy_fits(ours, api_value):
    """The API cuts economy to 2 decimals (4.1798 is shown as 4.17), so we accept the cut
    or the rounded value, and nothing looser: that is what makes the two ways of writing
    overs tell apart."""
    cut = math.floor(ours * 100 + 1e-9) / 100
    return abs(cut - api_value) < 1e-6 or abs(round(ours, 2) - api_value) < 1e-6


def _remember_votes(votes):
    """The API writes overs the same way for every player, so what one record taught us
    helps with the next one. It is saved in the cache file, so it survives a restart."""
    global _learned
    if max(_learned.values()) >= 50:             # sure enough: stop writing the file
        return
    _learned = {"cricket": _learned["cricket"] + votes.get("cricket", 0),
                "decimal": _learned["decimal"] + votes.get("decimal", 0)}
    _cache["__overs_votes__"] = dict(_learned)
    _save_cache()


def _learned_notation():
    cr, dec = _learned["cricket"], _learned["decimal"]
    if cr >= 3 and cr >= 3 * dec:
        return "cricket"
    if dec >= 3 and dec >= 3 * cr:
        return "decimal"
    return None


def _overs_notation(entries):
    """Which way the API writes overs is not documented. We find out from the data.
    Clue 0: whole overs (12, not 12.4) read the same in both ways, so nothing to decide.
    Clue 1: the API's own Economy Rate must match our arithmetic.
    Clue 2 (only if clue 1 cannot decide): in cricket notation the digit after the point
    is a ball count (0 to 5), so many entries without a single 6 to 9 point to it.
    Clue 3: what earlier players taught us (saved in the cache file).
    Give this function the entries of ALL formats of a player: the API writes overs the
    same way everywhere. If it still cannot be decided we say so and show no economy."""
    votes, tenths, positive = Counter(), [], []
    for e in entries:
        st = _stats(e)
        runs, overs, econ = _num(st.get("Runs Conceded")), _num(st.get("Overs")), _num(st.get("Economy Rate"))
        if overs is not None and overs > 0:
            positive.append(overs)
            if overs != int(overs):
                tenths.append(round((overs - int(overs)) * 10))
        if runs is None or overs is None or econ is None or overs <= 0:
            continue
        fits = []
        balls = _overs_to_balls(overs, "cricket")
        if balls and _economy_fits(runs / (balls / 6), econ):
            fits.append("cricket")
        if _economy_fits(runs / overs, econ):
            fits.append("decimal")
        if len(fits) == 1:
            votes[fits[0]] += 1
    if positive and all(o == int(o) for o in positive):
        return "cricket"                           # no fractions: both ways give the same numbers
    if votes:
        _remember_votes(votes)
        return votes.most_common(1)[0][0]
    if len(tenths) >= 8:
        return "decimal" if any(d > 5 for d in tenths) else "cricket"
    return _learned_notation()


def aggregate_bowling(entries, notation):
    """Totals over several years; average, economy and strike rate come from the totals."""
    keys = ("Innings", "Wickets", "Runs Conceded", "Maidens", "Four Wicket Hauls", "Five Wicket Hauls", "Ten Wicket Hauls")
    tot = {k: 0.0 for k in keys}
    balls, balls_ok = 0, notation is not None
    for e in entries:
        st = _stats(e)
        for k in keys:
            v = _num(st.get(k))
            if v is not None:
                tot[k] += v
        if balls_ok:
            b = _overs_to_balls(st.get("Overs"), notation)
            if b is None:
                balls_ok = False
            else:
                balls += b
    runs, wkts = tot["Runs Conceded"], tot["Wickets"]
    return {
        "innings": int(tot["Innings"]), "wickets": int(wkts), "runs_conceded": int(runs), "maidens": int(tot["Maidens"]),
        "four_wicket_hauls": int(tot["Four Wicket Hauls"]), "five_wicket_hauls": int(tot["Five Wicket Hauls"]),
        "overs": f"{balls // 6}.{balls % 6}" if balls_ok else None,
        "average": round(runs / wkts, 2) if wkts > 0 else None,
        "economy": round(runs / (balls / 6), 2) if balls_ok and balls > 0 else None,
        "strike_rate": round(balls / wkts, 1) if balls_ok and wkts > 0 else None,
    }


def _candidate(p):
    dob = p.get("dateOfBirth")
    born = None
    if isinstance(dob, (int, float)):
        born = datetime.fromtimestamp(dob / 1000, timezone.utc).year
    teams = p.get("teams") or []
    return {
        "id": p.get("id"), "name": p.get("longName") or p.get("name"),
        "gender": p.get("gender"), "born": born,
        "teams": [t.get("abbreviation") for t in teams if t.get("abbreviation")][:8],
        "current_teams": [t.get("abbreviation") for t in teams if t.get("isCurrent") and t.get("abbreviation")][:5],
    }


def _tokens(s):
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def _candidate_pool(q, cands):
    """The exact name first. Otherwise every player whose name contains all the words
    asked for (so 'Shaheen Afridi' finds 'Shaheen Shah Afridi'). Otherwise everyone found."""
    exact = [c for c in cands if (c["name"] or "").lower() == q.lower()]
    if exact:
        return exact
    qt = set(_tokens(q))
    contain = [c for c in cands if qt and qt <= set(_tokens(c["name"]))]
    return contain or cands


def resolve_player(name, team=None):
    """{'player': {...}} or {'ambiguous': [...]} or {'error': ...}. A team name
    narrows the search (for example the player's country)."""
    q = (name or "").strip()
    if not q:
        return {"error": "player name is empty"}
    if "_" in q:
        return {"error": f"'{q}' does not look like a player name"}
    params = {"name": q}
    if team:
        rt = resolve_team(team)
        if "team" not in rt:
            return rt
        params["teamId"] = rt["team"]["id"]
    body, err, _ = _call("/players", **params)
    if err:
        return err
    items = body.get("data", []) if isinstance(body, dict) else []
    if not items:
        return {"error": f"player not found: {q}"}
    cands = [_candidate(p) for p in items]
    pool = _candidate_pool(q, cands)
    if len(pool) == 1:
        return {"player": pool[0]}
    return {"ambiguous": pool[:8],
            "message": "several players match; ask the user which one (the teams and birth year tell them apart), "
                       "or search again with the player's country as the team"}


def fetch_player_record(pid):
    detail, err, t = _call(f"/players/{pid}")
    if err:
        return err
    rec = detail[0] if isinstance(detail, list) and detail else detail
    if not isinstance(rec, dict):
        return {"error": "unexpected player record"}
    rec["_fetched_at"] = t
    return rec


def player_form(player, years=PLAYER_YEARS, formats=None):
    rec = fetch_player_record(player["id"])
    if "error" in rec:
        return rec
    wanted = [_today().year - i for i in range(years)]
    out = {"player": player, "window_years": wanted,
           "fetched_at_utc": _stamp(rec.get("_fetched_at")), "age_minutes": _age_minutes(rec.get("_fetched_at")),
           "formats": {}, "formats_available": [b.get("format") for b in rec.get("summary") or []]}
    notation = _overs_notation([e for b in rec.get("summary") or [] for e in (b.get("bowling") or [])])
    for block in rec.get("summary") or []:
        fmt = block.get("format")
        if formats and fmt not in formats:
            continue
        bat_all = block.get("batting") or []
        in_window = [e for e in bat_all if e.get("year") in wanted]
        out["formats"][fmt] = {
            "batting_by_year": {e["year"]: aggregate_batting([e]) for e in sorted(in_window, key=lambda e: e["year"], reverse=True)},
            "batting_window": aggregate_batting(in_window) if in_window else None,
            "latest_year_with_data": max((e.get("year") for e in bat_all if e.get("year")), default=None),
        }
        bowl_all = block.get("bowling") or []
        bowled = sorted((e for e in bowl_all if e.get("year") in wanted and _bowled(e)),
                        key=lambda e: e["year"], reverse=True)
        out["formats"][fmt]["bowling_window"] = aggregate_bowling(bowled, notation) if bowled else None
        out["formats"][fmt]["bowling_by_year"] = {e["year"]: aggregate_bowling([e], notation) for e in bowled}
        out["formats"][fmt]["overs_notation"] = notation
    return out


def _pick_formats(forms, formats):
    if formats:
        return list(formats), []
    common = set(forms[0]["formats_available"])
    for f in forms[1:]:
        common &= set(f["formats_available"])
    intl = [x for x in ("Tests", "ODIs", "T20Is", "Test", "ODI", "T20I") if x in common]
    if intl:
        return intl, []
    return sorted(common)[:3], ["No international format is common to all these players; "
                                "showing other formats they share."]


def build_player_warnings(forms, chosen):
    w = []
    genders = {f["player"]["gender"] for f in forms if f["player"].get("gender")}
    if len(genders) > 1:
        w.append("These players are not of the same gender, so the comparison may not be meaningful.")
    for f in forms:
        for fmt in chosen:
            d = f["formats"].get(fmt)
            name = f["player"]["name"]
            if d is None:
                w.append(f"{name}: no {fmt} record at all.")
            elif d["batting_window"] is None:
                last = d["latest_year_with_data"]
                w.append(f"{name}: no {fmt} batting in {' or '.join(map(str, f['window_years']))}"
                         + (f" (latest year with data: {last})." if last else "."))
            elif d["batting_window"]["innings"] < 10:
                w.append(f"{name}: only {d['batting_window']['innings']} {fmt} innings in the window: a small sample.")
            bw = d["bowling_window"] if d else None
            if bw and bw["innings"] < 5:
                w.append(f"{name}: bowled in only {bw['innings']} {fmt} innings in the window: a small sample.")
            if bw and d["overs_notation"] is None:
                w.append(f"{name}: the way overs are written could not be checked, so {fmt} economy and strike rate are not shown.")
    w.append("These are yearly totals, not the last few innings, and the data refreshes once a day.")
    w.append("Batting and bowling are compared; fielding is not.")
    return w


def estimate_player_comparison_cost(names, teams=None):
    cost = 0
    teams = teams or [None] * len(names)
    for n, t in zip(names, teams):
        params = {"name": n.strip()}
        if t:
            tid = KNOWN_TEAMS.get(t.strip().lower(), {}).get("id")
            if tid:
                params["teamId"] = tid
        entry = _cache_entry("/players", params)
        if entry is None:
            cost += 2                                   # search + record
            continue
        items = entry["body"].get("data", []) if isinstance(entry["body"], dict) else []
        cands = [_candidate(p) for p in items]
        pool = _candidate_pool(n.strip(), cands)
        cost += 0 if len(pool) == 1 and _cached(f"/players/{pool[0]['id']}", {}) else 1
    return cost


def compare_players(names, formats=None, years=PLAYER_YEARS, teams=None):
    if len(names) < 2:
        return {"error": "please give at least two players"}
    teams = teams or [None] * len(names)
    players = []
    for n, t in zip(names, teams):                      # stop at the first problem: nothing more is spent
        r = resolve_player(n, t)
        if "player" not in r:
            return {"problem_with": n, **r}
        players.append(r["player"])
    if len({p["id"] for p in players}) < len(players):
        return {"error": "please give different players"}
    forms = []
    for p in players:
        f = player_form(p, years, formats)
        if "error" in f:
            return f
        forms.append(f)
    chosen, extra = _pick_formats(forms, formats)
    return {"players": forms, "formats": chosen, "warnings": extra + build_player_warnings(forms, chosen),
            "quota": quota(),
            "caution": "A comparison of recent yearly totals, not a prediction."}


def _na(v):
    """n/a (not available) instead of None. For a batting average it means he was not out in every innings."""
    return "n/a" if v is None else v


def print_player_comparison(res):
    if "problem_with" in res and "ambiguous" in res:
        print(f"Could not tell which player '{res['problem_with']}' is. Candidates:")
        for i, c in enumerate(res["ambiguous"], 1):
            print(f"  {i}. {c['name']} | born {c['born']} | {c['gender']} | teams: {', '.join(c['teams'][:6])} "
                  f"| current: {', '.join(c['current_teams']) or 'none listed'}")
        print("\nRun again with the exact name, or add the country in brackets, for example:")
        print(f"  players ... vs {res['problem_with']} (Pakistan)")
        return
    if "players" not in res:
        print(res)
        return
    print("Players chosen (check that these are the ones you meant):")
    for f in res["players"]:
        p = f["player"]
        print(f"  {p['name']} | born {p['born']} | {p['gender']} | teams: {', '.join(p['teams'][:6])} | current: {', '.join(p['current_teams']) or 'none listed'}")
    for fmt in res["formats"]:
        print(f"\n=== {fmt} (years {res['players'][0]['window_years']}) ===")
        for f in res["players"]:
            d = f["formats"].get(fmt) or {}
            b = d.get("batting_window")
            who = f["player"]["name"]
            if b:
                print(f"  {who}: {b['matches']} matches, {b['innings']} inns, {b['runs']} runs, avg {_na(b['average'])}, "
                      f"SR {_na(b['strike_rate'])}, HS {b['high_score']}, 50s {b['fifties']}, 100s {b['hundreds']}")
                for yr, y in d["batting_by_year"].items():
                    print(f"      {yr}: {y['runs']} runs in {y['innings']} inns, avg {_na(y['average'])}, SR {_na(y['strike_rate'])}")
            else:
                print(f"  {who}: no batting in the window")
            bw = d.get("bowling_window")
            if bw:
                print(f"      bowling: {bw['innings']} inns, {bw['wickets']} wkts, {bw['runs_conceded']} runs, avg {_na(bw['average'])}, "
                      f"econ {_na(bw['economy'])}, SR {_na(bw['strike_rate'])}, 5w {bw['five_wicket_hauls']}")
    print("\nWarnings:")
    for w in res["warnings"]:
        print("  -", w)
    print("\nquota:", res["quota"])
    print(res["caution"])


# ------------------------------------------------------------
# A small diagnostic: does the match-history route work on this plan?
# ------------------------------------------------------------
def probe_history(name):
    r = resolve_team(name)
    if "team" not in r:
        print(r)
        return
    team, season = r["team"], _today().year
    for side in ("homeTeamId", "awayTeamId"):
        body, err, _ = _call("/matches", **_matches_params(side, team["id"], season))
        if err:
            print(side, "ERROR:", err)
            continue
        data = body.get("data", []) if isinstance(body, dict) else []
        dates = [(g.get("startDate") or "")[:10] for g in data]
        order = ("newest first" if dates == sorted(dates, reverse=True)
                 else "oldest first" if dates == sorted(dates) else "mixed")
        pg = (body.get("pagination") or {}) if isinstance(body, dict) else {}
        print(f"\n{side}={team['id']} season={season}: returned {len(data)}, totalCount {pg.get('totalCount')}, order: {order}")
        if dates:
            print("  dates:", min(dates), "to", max(dates))
        print("  states: ", dict(Counter((g.get('state') or {}).get('description') for g in data)))
        print("  formats:", dict(Counter(g.get('format') for g in data)))
        print("  league seasons:", dict(Counter((g.get('league') or {}).get('season') for g in data)))
        print("  plan:", body.get("plan") if isinstance(body, dict) else None)
    print("\nquota:", quota())


def probe_player(name):
    """2 calls: find a player by name, then read his record. Prints the raw
    shape so the player part of the data layer can be written from real data."""
    body, err, _ = _call("/players", name=name)
    if err:
        print("ERROR:", err)
        return
    items = body.get("data", []) if isinstance(body, dict) else []
    print(f"players matching '{name}': {len(items)} | pagination: {body.get('pagination')} | plan: {body.get('plan')}")
    for p in items[:8]:
        c = _candidate(p)
        print("  ", c["id"], "|", c["name"], "| born", c["born"], "|", c["gender"], "| teams:", c["teams"][:8])
    if not items:
        return
    print("\nraw first candidate:", json.dumps(items[0])[:700])
    exact = [p for p in items if (p.get("longName") or "").lower() == name.lower()]
    pick = (exact or items)[0]
    detail, err, _ = _call(f"/players/{pick['id']}")
    if err:
        print("ERROR:", err)
        return
    rec = detail[0] if isinstance(detail, list) and detail else detail
    print("\nplayer record for id", pick["id"], "| top-level keys:", list(rec.keys()) if isinstance(rec, dict) else type(rec))
    print(json.dumps(rec)[:2500])
    print("\nquota:", quota())


def probe_player_structure(name, team=None):
    """Shows which formats, years and statistic names a player record contains.
    Costs 0 calls if the record is already saved from an earlier run."""
    r = resolve_player(name, team)
    if "player" not in r:
        print(r)
        return
    rec = fetch_player_record(r["player"]["id"])
    if "error" in rec:
        print(rec)
        return
    print("player:", r["player"])
    for block in rec.get("summary") or []:
        print("\nformat:", block.get("format"), "| sections:", [k for k in block if k != "format"])
        for sec in [k for k in block if k != "format"]:
            entries = block.get(sec) or []
            if not isinstance(entries, list) or not entries:
                continue
            years = [e.get("year") for e in entries if isinstance(e, dict)]
            names = [s.get("displayName") for s in (entries[-1].get("statistics") or [])]
            print(f"  {sec}: years {min(years)}-{max(years)} ({len(years)} entries) | statistics: {names}")
    print("\nquota:", quota())


MODES = ("teams", "players", "probe", "probe_player", "probe_player_structure", "probe_bowling")


def split_team_hints(names):
    """['Shaheen Afridi (Pakistan)', 'Bumrah'] -> (['Shaheen Afridi', 'Bumrah'], ['Pakistan', None])"""
    clean, teams = [], []
    for n in names:
        m = re.match(r"^(.*?)\s*\(([^)]+)\)\s*$", n)
        clean.append(m.group(1).strip() if m else n)
        teams.append(m.group(2).strip() if m else None)
    return clean, (teams if any(teams) else None)


def _split_names(words):
    return [n.strip() for n in re.split(r"\s+vs\.?\s+|,", " ".join(words), flags=re.I) if n.strip()]


def parse_cli(args):
    """-> (mode, data). A mistyped command is refused here, before any API call."""
    args = list(args)
    if not args:
        return "teams", (["Pakistan", "India"], DEFAULT_GAMES)
    first = args[0].lower()
    if first in MODES:
        rest = args[1:]
    elif "_" in first or first.startswith("probe"):
        return "error", f"unknown command '{args[0]}'. Commands: {', '.join(MODES)}"
    else:
        first, rest = "teams", args
    if first.startswith("probe"):
        return first, " ".join(rest)
    games = DEFAULT_GAMES
    if first == "teams" and rest and rest[-1].isdigit():
        games, rest = int(rest[-1]), rest[:-1]
    names = _split_names(rest)
    if first == "teams":
        if len(names) == 1 and len(rest) == 2:          # old style: Pakistan India
            names = rest
        if len(names) != 2:
            return "error", "give exactly two teams, for example: teams Sri Lanka vs India 10"
        return "teams", (names, games)
    if len(names) < 2:
        return "error", "give at least two players, separated by vs or a comma"
    return "players", names


def probe_bowling(name):
    """Shows raw bowling numbers and what our arithmetic makes of them.
    0 calls if the record is saved, otherwise 2."""
    r = resolve_player(name)
    if "player" not in r:
        print(r)
        return
    rec = fetch_player_record(r["player"]["id"])
    if "error" in rec:
        print(rec)
        return
    print("player:", r["player"]["name"], r["player"]["born"], r["player"]["teams"][:5])
    wanted = [_today().year - i for i in range(PLAYER_YEARS)]
    notation = _overs_notation([e for b in rec.get("summary") or [] for e in (b.get("bowling") or [])])
    print("overs notation (all formats together):", notation)
    for block in rec.get("summary") or []:
        bowl = block.get("bowling") or []
        bowled = sorted((e for e in bowl if _bowled(e)), key=lambda e: e["year"])
        print(f"\n{block.get('format')}: bowled in {len(bowled)} of {len(bowl)} years")
        for e in bowled[-3:]:
            print("  ", e["year"], _stats(e))
        window = [e for e in bowled if e["year"] in wanted]
        if window:
            print("   window", wanted, "->", aggregate_bowling(window, notation))
    print("\nquota:", quota())


def main():
    print("cricket_data version:", VERSION)
    mode, data = parse_cli(sys.argv[1:])
    if mode == "error":
        print(data)                                       # nothing was spent
        return
    from google.colab import userdata
    configure(userdata.get("HIGHLIGHTLY_API_KEY"))
    load_cache()
    if mode == "probe":
        probe_history(data or "Pakistan")
    elif mode == "probe_player":
        probe_player(data or "Babar Azam")
    elif mode == "probe_player_structure":
        probe_player_structure(data or "Babar Azam")
    elif mode == "probe_bowling":
        probe_bowling(data or "Babar Azam")
    elif mode == "players":
        names, teams = split_team_hints(data)
        print("estimated new calls:", estimate_player_comparison_cost(names, teams))
        print_player_comparison(compare_players(names, teams=teams))
    else:
        names, games = data
        print("estimated new calls:", estimate_team_preview_cost(names[0], names[1], games))
        print_preview(compare_teams(names[0], names[1], games))


load_cache()

if __name__ == "__main__":
    main()
