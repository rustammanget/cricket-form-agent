# Automatic tests for cricket_data.py. They never touch the real API: a fake
# server returns data shaped like the real output you pasted on 2026-12-09.
#
# Run in Colab:   !python -m unittest -v test_cricket_data
import os
import tempfile
import threading
import time as real_time
import unittest
from datetime import date, datetime, timedelta

import cricket_data as c


def G(day, fmt, home, away, league, report, gid=None, days=None, state="Finished", season=2026):
    start = datetime.strptime(day, "%Y-%m-%d")
    span = days if days is not None else (3 if fmt == "TEST" else 0)
    return {"id": gid or f"{day}-{home}-{away}", "startDate": day + "T00:00:00.000Z",
            "endDate": (start + timedelta(days=span)).strftime("%Y-%m-%d") + "T00:00:00.000Z",
            "format": fmt, "dayType": "MULTI" if span else "SINGLE",
            "homeTeam": {"id": "1", "name": home}, "awayTeam": {"id": "2", "name": away},
            "league": {"name": league, "season": season},
            "state": {"description": state, "report": report,
                      "teams": {"home": {"score": "1/1"}, "away": {"score": "2/2"}}}}


SIXES = "Hong Kong International Sixes"
PAK = [G("2026-11-17", "TEST", "Pakistan", "Sri Lanka", "Sri Lanka in Pakistan", "Pakistan won by 8 wickets"),
       G("2026-11-09", "TEST", "Pakistan", "Sri Lanka", "Sri Lanka in Pakistan", "Match drawn"),
       G("2026-11-01", "ODI", "Oman", "Pakistan", SIXES, "Pakistan won by 18 runs"),
       G("2026-10-31", "ODI", "Hong Kong", "Pakistan", SIXES, "Pakistan won by 6 wickets (with 9 balls remaining)"),
       G("2026-10-31", "ODI", "Pakistan", "Sri Lanka", "Pakistan Triangular Series", "Pakistan won by 3 wickets (with 9 balls remaining)")]
IND = [G("2026-11-27", "TEST", "New Zealand", "India", "India in New Zealand", "Match drawn"),
       G("2026-11-19", "TEST", "New Zealand", "India", "India in New Zealand", "Match drawn"),
       G("2026-11-15", "ODI", "New Zealand", "India", "India in New Zealand", "India won by 22 runs"),
       G("2026-11-13", "ODI", "New Zealand", "India", "India in New Zealand", "New Zealand won by 244 runs"),
       G("2026-11-07", "ODI", "New Zealand", "India", "India in New Zealand", "India won by 4 runs (DLS method)")]
H2H = [G("2026-10-30", "ODI", "India", "Pakistan", SIXES, "Pakistan won by 4 wickets (with 13 balls remaining)"),
       G("2026-10-03", "T20", "India", "Pakistan", "Asian Games Men's Cricket Competition", "India won by 19 runs"),
       G("2026-02-15", "T20", "India", "Pakistan", "ICC Men's T20 World Cup", "India won by 61 runs"),
       G("2025-11-07", "TEST", "India", "Pakistan", SIXES, "India won by 2 runs (DLS method)", days=0),
       G("2025-09-28", "T20", "India", "Pakistan", "Asia Cup", "India won by 5 wickets (with 2 balls remaining)"),
       G("2025-09-21", "T20", "India", "Pakistan", "Asia Cup", "India won by 6 wickets (with 7 balls remaining)"),
       G("2025-09-14", "T20", "India", "Pakistan", "Asia Cup", "India won by 7 wickets (with 25 balls remaining)"),
       G("2025-02-23", "ODI", "Pakistan", "India", "ICC Champions Trophy", "India won by 6 wickets (with 45 balls remaining)"),
       G("2024-11-01", "T20", "India", "Pakistan", SIXES, "Pakistan won by 6 wickets (with 6 balls remaining)"),
       G("2024-06-09", "T20", "India", "Pakistan", "ICC Men's T20 World Cup", "India won by 6 runs")]


def stat_line(year, matches, innings, runs, fours, sixes, fifties, hundreds, balls, ducks, not_outs, hs, avg=None, sr=None):
    values = [("Matches", matches), ("Innings", innings), ("Runs", runs), ("Fours", fours), ("Sixes", sixes),
              ("Fifties", fifties), ("Hundreds", hundreds), ("Balls Faced", balls), ("Ducks", ducks),
              ("Not Outs", not_outs), ("High Score", hs)]
    if avg is not None:
        values += [("Batting Average", avg), ("Strike Rate", sr)]
    return {"year": year, "statistics": [{"value": v, "displayName": k} for k, v in values]}


# Real numbers from the record pasted on 2026-12-10 (the printout stopped inside 2019, so
# 2019 has no average or strike rate of its own).
B16 = stat_line(2016, 4, 4, 116, 11, 2, 1, 0, 90, 0, 3, "55*", 116, 128.88)
B17 = stat_line(2017, 10, 10, 352, 33, 4, 1, 0, 294, 0, 1, 86, 39.11, 119.72)
B18 = stat_line(2018, 12, 12, 563, 54, 7, 6, 0, 445, 0, 3, "97*", 62.55, 126.51)
B19 = stat_line(2019, 10, 10, 374, 41, 7, 4, 0, 273, 0, 1, 90)
BABAR = {"id": "id-babar", "longName": "Babar Azam", "gender": "M", "dateOfBirth": 782179200000,
         "teams": [{"id": 47112452, "abbreviation": "DV", "isCurrent": True},
                   {"id": 387, "abbreviation": "PAK", "isCurrent": False}]}
BABAR_REC = {"id": "id-babar", "longName": "Babar Azam", "gender": "M",
             "summary": [{"format": "T20Is", "batting": [B16, B17, B18, B19]}]}
OTHER = {"id": "id-b", "longName": "Test Player B", "gender": "M", "dateOfBirth": 800000000000,
         "teams": [{"id": 352, "abbreviation": "IND", "isCurrent": True}]}
OTHER_REC = {"id": "id-b", "longName": "Test Player B",
             "summary": [{"format": "T20Is", "batting": [stat_line(2018, 6, 6, 200, 20, 5, 1, 0, 150, 0, 0, 71),
                                                         stat_line(2019, 5, 5, 150, 15, 3, 0, 0, 120, 1, 1, 60)]},
                         {"format": "ODIs", "batting": [stat_line(2019, 3, 3, 90, 8, 1, 0, 0, 100, 0, 0, 50)]}]}


class Resp:
    def __init__(self, code, body, left=50, extra=None):
        self.status_code, self._b = code, body
        self.headers = {"x-ratelimit-requests-remaining": str(left), "x-ratelimit-requests-limit": "100"}
        self.headers.update(extra or {})
        self.text = str(body)

    def json(self):
        return self._b


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def time(self):
        return self.now


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        c.reset_state(cache_file=os.path.join(self.tmp, "cache.json"))
        c.configure("k")
        self.calls = []
        self.mode = "ok"
        self.left = 50
        self.extra = {}
        self.matches = {}              # (side, season) -> list of matches
        self.players = {}              # name or (name, teamId) -> candidates
        self.records = {}              # player id -> player record
        self.sleep = 0
        self.clock = Clock()
        c.time = self.clock
        c._today = lambda: date(2026, 12, 9)
        c.requests.get = self.fake

    def tearDown(self):
        c.time = real_time

    def fake(self, url, params=None, headers=None, timeout=0):
        path = url.replace(c.BASE, "")
        self.calls.append((path, dict(params or {})))
        if self.sleep:
            real_time.sleep(self.sleep)
        if self.mode == "429":
            return Resp(429, {}, 0, self.extra)
        if self.mode == "400" and path == "/matches":
            return Resp(400, {"message": "bad request"}, self.left)
        self.left -= 1
        left = 0 if self.mode == "last" else self.left
        if path == "/last-five-games":
            return Resp(200, PAK if params["teamId"] == "387" else IND, left)
        if path == "/head-2-head":
            return Resp(200, H2H, left)
        if path == "/teams":
            n = params.get("name", "")
            if n == "Zimbabwe":
                return Resp(200, {"data": [{"id": "9", "name": "Zimbabwe", "abbreviation": "ZIM"}]}, left)
            if n == "Austra":
                return Resp(200, {"data": [{"id": "20", "name": "Australia", "abbreviation": "AUS"},
                                           {"id": "21", "name": "Australia Women", "abbreviation": "AUSW"}]}, left)
            return Resp(200, {"data": []}, left)
        if path == "/matches":
            side = "homeTeamId" if "homeTeamId" in params else "awayTeamId"
            items = self.matches.get((side, params["season"]), [])
            off, lim = params["offset"], params["limit"]
            return Resp(200, {"data": items[off:off + lim],
                              "pagination": {"totalCount": len(items), "offset": off, "limit": lim}}, left)
        if path == "/players":
            items = self.players.get((params["name"], params.get("teamId")), self.players.get(params["name"], []))
            return Resp(200, {"data": items, "pagination": {"totalCount": len(items)}}, left)
        if path.startswith("/players/"):
            rec = self.records.get(path.split("/")[-1])
            return Resp(200, [rec], left) if rec else Resp(404, {}, left)
        return Resp(404, {}, left)

    def n(self, path):
        return sum(1 for p, _ in self.calls if p == path)


class ParseTests(unittest.TestCase):
    def test_results(self):
        cases = [("Pakistan won by 8 wickets", "Pakistan", "W"), ("New Zealand won by 244 runs", "India", "L"),
                 ("Match drawn", "India", "D"), ("Match tied", "India", "T"), ("No result", "India", "NR"),
                 ("Match abandoned", "India", "NR"), ("", "India", "?"),
                 ("Match tied (India won the super over)", "India", "W"),
                 ("Match tied (India won the super over)", "Pakistan", "L"),
                 ("India won by 4 runs (DLS method)", "India", "W")]
        for report, team, want in cases:
            self.assertEqual(c.parse_result(report, team), want, (report, team))

    def test_label_doubtful(self):
        self.assertFalse(c._label_doubtful({"dayType": "MULTI"}, "TEST"))
        self.assertTrue(c._label_doubtful({"startDate": "2025-11-07", "endDate": "2025-11-07"}, "TEST"))
        self.assertTrue(c._label_doubtful({"dayType": "MULTI"}, "ODI"))
        self.assertFalse(c._label_doubtful({}, "TEST"))            # no information: do not guess

    def test_team_kind(self):
        self.assertEqual(c.team_kind("Pakistan"), "senior men's team")
        self.assertEqual(c.team_kind("Pakistan Women"), "women's team")
        self.assertEqual(c.team_kind("India U19"), "under-19 team")
        self.assertEqual(c.team_kind("India A"), "A team")


class PreviewTests(Base):
    def test_form_sorted_and_sixes_left_out(self):
        shuffled = [PAK[3], PAK[0], PAK[4], PAK[2], PAK[1]]
        f = c._build_form({"id": "387", "name": "Pakistan"}, shuffled, "test", None)
        self.assertEqual(f["form_all"], "WDWWW")           # sorted newest first by the code itself
        self.assertEqual(f["form_standard"], "WDW")
        self.assertEqual((f["standard_games"], f["excluded_games"]), (3, 2))
        self.assertEqual(f["counts_standard"], {"W": 2, "D": 1})

    def test_head_to_head(self):
        a, b = c.KNOWN_TEAMS["pakistan"], c.KNOWN_TEAMS["india"]
        h = c.head_to_head(a, b)
        self.assertEqual((h["tally_all"]["Pakistan"], h["tally_all"]["India"]), (2, 8))
        self.assertEqual((h["tally_standard"]["Pakistan"], h["tally_standard"]["India"]), (0, 7))
        self.assertEqual(h["standard_meetings"], 7)
        self.assertEqual(h["formats_standard"], {"T20": 6, "ODI": 1})

    def test_cost_and_cache(self):
        self.assertEqual(c.estimate_team_preview_cost("Pakistan", "India", games=5), 3)
        res = c.compare_teams("pakistan", "IND", games=5)
        self.assertEqual(len(self.calls), 3)
        self.assertNotIn("error", res)
        self.assertEqual(c.estimate_team_preview_cost("Pakistan", "India", games=5), 0)
        c.compare_teams("Pakistan", "India", games=5)
        self.assertEqual(len(self.calls), 3)                # repeat costs nothing
        c.reset_state(cache_file=c.CACHE_FILE, keep_cache=True)   # like a restart: cache comes back from disk
        c.compare_teams("Pakistan", "India", games=5)
        self.assertEqual(len(self.calls), 3)

    def test_ambiguous_team_stops_early(self):
        res = c.compare_teams("Austra", "Zimbabwe")         # Zimbabwe would need a lookup of its own
        self.assertIn("ambiguous", res)
        self.assertEqual(len(self.calls), 1)                # only the first lookup was spent
        self.assertEqual(res["ambiguous"][1]["kind"], "women's team")

    def test_same_team_twice(self):
        self.assertIn("error", c.compare_teams("Pakistan", "PAK"))
        self.assertEqual(len(self.calls), 0)

    def test_warnings_have_numbers(self):
        w = " | ".join(c.compare_teams("Pakistan", "India", games=5)["warnings"])
        self.assertIn("Pakistan: only 3 standard game(s) in the sample (2 left out", w)
        self.assertIn("latest game was 22 days ago (2026-11-17)", w)
        self.assertNotIn("India's latest game", w)           # 12 days: not worth a warning
        self.assertIn("Formats differ", w)
        self.assertIn("Most standard head-to-head meetings (6 of 7) were T20", w)

    def test_warning_wording_when_all_asked_games_were_found(self):
        games = [G(f"2026-10-{d:02d}", "ODI", "Pakistan", "Oman", "Series", "Pakistan won by 1 run") for d in range(1, 11)]
        games += [G(f"2026-11-{d:02d}", "ODI", "Pakistan", "Oman", SIXES, "Pakistan won by 1 run") for d in range(1, 5)]
        f = c._build_form({"id": "387", "name": "Pakistan"}, games, "test", None, requested=10)
        w = " | ".join(c.build_warnings([f, f], {"formats_standard": {}}))
        self.assertIn("Pakistan: 10 standard games used; 4 other game(s) (for example Sixes) left out.", w)
        self.assertNotIn("only", w)

    def test_head_to_head_warning_shows_real_shares(self):
        def team(name, t20, odi, test):
            g = [G(f"2026-01-{i + 1:02d}", "T20", name, "X", "S", "") for i in range(t20)]
            g += [G(f"2026-02-{i + 1:02d}", "ODI", name, "X", "S", "") for i in range(odi)]
            g += [G(f"2026-03-{i + 1:02d}", "TEST", name, "X", "S", "") for i in range(test)]
            return c._build_form({"id": name, "name": name}, g, "test", None, requested=10)
        h = c.head_to_head(c.KNOWN_TEAMS["pakistan"], c.KNOWN_TEAMS["india"])
        w = " | ".join(c.build_warnings([team("Pakistan", 3, 5, 2), team("India", 4, 4, 2)], h))
        self.assertIn("only 3 of 10 of Pakistan's and 4 of 10 of India's recent standard games were T20", w)
        w2 = " | ".join(c.build_warnings([team("Pakistan", 6, 2, 2), team("India", 7, 2, 1)], h))
        self.assertNotIn("Most standard head-to-head", w2)       # form is mostly T20 too: no warning

    def test_same_day_games_ordered_by_start_time(self):
        a = G("2026-10-31", "ODI", "Pakistan", "A", "S1", "Pakistan won by 1 run", gid="a"); a["startTime"] = "2026-10-31T05:00:00.000Z"
        b = G("2026-10-31", "ODI", "Pakistan", "B", "S2", "Pakistan won by 1 run", gid="b"); b["startTime"] = "2026-10-31T11:00:00.000Z"
        f = c._build_form({"id": "387", "name": "Pakistan"}, [a, b], "test", None)
        self.assertEqual([g["id"] for g in f["games"]], ["b", "a"])      # the later game first

    def test_data_age_is_reported(self):
        a, b = c.KNOWN_TEAMS["pakistan"], c.KNOWN_TEAMS["india"]
        c.team_form(a)
        self.clock.now += 90 * 60
        f = c.team_form(a)                                   # served from the saved answer
        self.assertEqual(f["age_minutes"], 90)
        self.assertEqual(len(self.calls), 1)


class PlayerProbeTests(Base):
    def test_ttl_rules(self):
        self.assertEqual(c._ttl("/players/123"), 24 * 3600)
        self.assertIsNone(c._ttl("/teams"))
        self.assertIsNone(c._ttl("/teams/387"))
        self.assertEqual(c._ttl("/last-five-games"), 6 * 3600)

    def test_probe_player_uses_two_calls_and_does_not_crash(self):
        orig = self.fake
        def fake(url, params=None, headers=None, timeout=0):
            path = url.replace(c.BASE, "")
            if path == "/players":
                self.calls.append((path, dict(params)))
                return Resp(200, {"data": [{"id": 7, "name": "Babar Azam", "teams": [{"abbreviation": "PAK"}]}],
                                  "pagination": {"totalCount": 1}})
            if path == "/players/7":
                self.calls.append((path, {}))
                return Resp(200, [{"id": 7, "name": "Babar Azam", "stats": {"T20": {"2026": {"runs": 100}}}}])
            return orig(url, params, headers, timeout)
        c.requests.get = fake
        c.probe_player("Babar Azam")
        self.assertEqual(len(self.calls), 2)
        c.probe_player("Babar Azam")                            # a second look is free
        self.assertEqual(len(self.calls), 2)


class PlayerTests(Base):
    def setUp(self):
        super().setUp()
        self.players["Babar Azam"] = [BABAR]
        self.players["Test Player B"] = [OTHER]
        self.records["id-babar"], self.records["id-b"] = BABAR_REC, OTHER_REC
        c._today = lambda: date(2019, 6, 1)                 # window = 2019 and 2018

    def test_our_arithmetic_matches_the_apis_own_numbers(self):
        for entry, avg, sr in [(B16, 116, 128.88), (B17, 39.11, 119.72), (B18, 62.55, 126.51)]:
            r = c.aggregate_batting([entry])
            self.assertAlmostEqual(r["average"], avg, delta=0.02)
            self.assertAlmostEqual(r["strike_rate"], sr, delta=0.02)

    def test_totals_come_from_sums_not_from_averaging_averages(self):
        r = c.aggregate_batting([B16, B17])
        self.assertEqual((r["runs"], r["innings"], r["not_outs"]), (468, 14, 4))
        self.assertEqual(r["average"], 46.8)                          # 468 / (14 - 4)
        self.assertNotAlmostEqual(r["average"], (116 + 39.11) / 2, delta=1)
        self.assertEqual(r["strike_rate"], 121.88)                     # 468 / 384 * 100

    def test_high_score_keeps_the_star(self):
        self.assertEqual(c.aggregate_batting([B18, B19])["high_score"], "97*")
        self.assertEqual(c.aggregate_batting([B19])["high_score"], "90")
        self.assertIsNone(c.aggregate_batting([stat_line(2020, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, None)])["high_score"])

    def test_never_out_has_no_average(self):
        r = c.aggregate_batting([stat_line(2020, 2, 2, 50, 4, 1, 0, 0, 40, 0, 2, "30*")])
        self.assertIsNone(r["average"])

    def test_birth_year_from_milliseconds(self):
        self.assertEqual(c._candidate(BABAR)["born"], 1994)
        self.assertEqual(c._candidate(BABAR)["current_teams"], ["DV"])

    def test_exact_name_wins_over_partial_matches(self):
        self.players["Babar Azam"] = [dict(BABAR, id="x", longName="Babar Azam Khan"), BABAR]
        self.assertEqual(c.resolve_player("Babar Azam")["player"]["id"], "id-babar")

    def test_two_exact_matches_are_ambiguous(self):
        self.players["Babar Azam"] = [BABAR, dict(BABAR, id="other")]
        r = c.resolve_player("Babar Azam")
        self.assertEqual(len(r["ambiguous"]), 2)
        self.assertEqual(r["ambiguous"][0]["teams"], ["DV", "PAK"])

    def test_team_hint_narrows_the_search(self):
        self.players[("Babar Azam", "387")] = [BABAR]
        self.assertIn("player", c.resolve_player("Babar Azam", team="Pakistan"))
        self.assertEqual(self.calls[-1][1], {"name": "Babar Azam", "teamId": "387"})

    def test_not_found_and_empty(self):
        self.assertIn("not found", c.resolve_player("Nobody")["error"])
        self.assertIn("error", c.resolve_player("  "))

    def test_two_players_cost_four_calls_then_nothing(self):
        self.assertEqual(c.estimate_player_comparison_cost(["Babar Azam", "Test Player B"]), 4)
        res = c.compare_players(["Babar Azam", "Test Player B"])
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(c.estimate_player_comparison_cost(["Babar Azam", "Test Player B"]), 0)
        c.compare_players(["Babar Azam", "Test Player B"])
        self.assertEqual(len(self.calls), 4)
        b = res["players"][0]["formats"]["T20Is"]["batting_window"]
        self.assertEqual((b["runs"], b["innings"], b["not_outs"]), (937, 22, 4))
        self.assertEqual((b["average"], b["strike_rate"]), (52.06, 130.5))
        self.assertEqual(res["formats"], ["T20Is"])                    # ODIs only exist for one player

    def test_stops_at_the_first_ambiguous_player(self):
        self.players["Babar Azam"] = [BABAR, dict(BABAR, id="other")]
        res = c.compare_players(["Babar Azam", "Test Player B"])
        self.assertEqual(res["problem_with"], "Babar Azam")
        self.assertIn("ambiguous", res)
        self.assertEqual(len(self.calls), 1)

    def test_window_only_uses_wanted_years(self):
        f = c.player_form(c._candidate(BABAR))
        self.assertEqual(sorted(f["formats"]["T20Is"]["batting_by_year"]), [2018, 2019])
        self.assertEqual(f["formats"]["T20Is"]["latest_year_with_data"], 2019)

    def test_warnings(self):
        c._today = lambda: date(2026, 12, 10)                          # nothing in 2026 or 2025
        w = " | ".join(c.compare_players(["Babar Azam", "Test Player B"])["warnings"])
        self.assertIn("Babar Azam: no T20Is batting in 2026 or 2025 (latest year with data: 2019).", w)
        self.assertIn("yearly totals", w)
        c._today = lambda: date(2019, 6, 1)
        w = " | ".join(c.compare_players(["Babar Azam", "Test Player B"], years=1)["warnings"])   # 2019 only
        self.assertIn("Test Player B: only 5 T20Is innings in the window: a small sample.", w)
        self.assertNotIn("Babar Azam: only", w)                         # 10 innings is enough
        self.records["id-b"] = dict(OTHER_REC)
        self.players["Test Player B"] = [dict(OTHER, gender="F")]
        c.reset_state(cache_file=c.CACHE_FILE)
        w = " | ".join(c.compare_players(["Babar Azam", "Test Player B"])["warnings"])
        self.assertIn("not of the same gender", w)

    def test_one_player_or_the_same_player_twice_is_refused(self):
        self.assertIn("error", c.compare_players(["Babar Azam"]))
        self.assertIn("error", c.compare_players(["Babar Azam", "Babar Azam"]))


class CommandLineTests(Base):
    def test_commands(self):
        P = c.parse_cli
        self.assertEqual(P(["teams", "Sri", "Lanka", "vs", "New", "Zealand", "5"]), ("teams", (["Sri Lanka", "New Zealand"], 5)))
        self.assertEqual(P(["Pakistan", "India"]), ("teams", (["Pakistan", "India"], 10)))
        self.assertEqual(P(["Pakistan", "India", "7"]), ("teams", (["Pakistan", "India"], 7)))
        self.assertEqual(P(["players", "Babar", "Azam", "vs", "Virat", "Kohli"]), ("players", ["Babar Azam", "Virat Kohli"]))
        self.assertEqual(P(["players", "A B, C D, E F"]), ("players", ["A B", "C D", "E F"]))
        self.assertEqual(P(["probe_player_structure", "Babar", "Azam"]), ("probe_player_structure", "Babar Azam"))
        self.assertEqual(P(["probe", "Pakistan"]), ("probe", "Pakistan"))

    def test_mistakes_are_refused_before_any_call(self):
        for bad in (["probe_playr", "Babar"], ["probe_players", "x"], ["Sri", "Lanka", "India"], ["teams", "Pakistan"],
                    ["players", "OnlyOne"]):
            self.assertEqual(c.parse_cli(bad)[0], "error", bad)
        self.assertEqual(len(self.calls), 0)

    def test_command_words_never_reach_the_api(self):
        self.assertIn("error", c.resolve_team("probe_player_structure"))
        self.assertIn("error", c.resolve_player("probe_player_structure"))
        self.assertIn("error", c.compare_teams("probe_player_structure", "Babar"))
        self.assertEqual(len(self.calls), 0)

    def test_a_lookup_that_found_nothing_is_remembered_only_for_an_hour(self):
        self.assertIn("error", c.resolve_team("Atlantis"))
        self.assertIn("error", c.resolve_team("Atlantis"))
        self.assertEqual(self.n("/teams"), 1)                      # second one came from the saved answer
        self.clock.now += 61 * 60
        c.resolve_team("Atlantis")
        self.assertEqual(self.n("/teams"), 2)                      # asked again after an hour
        c.resolve_team("Zimbabwe")
        self.clock.now += 5 * 24 * 3600
        c.resolve_team("Zimbabwe")
        self.assertEqual(self.n("/teams"), 3)                      # a team that exists is kept for ever


def bowl_line(year, innings, overs, runs, wickets, econ, maidens=1):
    rows = [("Season", str(year)), ("Matches", 10), ("Innings", innings), ("Overs", overs), ("Runs Conceded", runs),
            ("Maidens", maidens), ("Wickets", wickets), ("Four Wicket Hauls", 0), ("Five Wicket Hauls", 0),
            ("Ten Wicket Hauls", 0), ("Economy Rate", econ)]
    return {"year": year, "statistics": [{"value": v, "displayName": k} for k, v in rows]}


def no_bowl(year):
    return {"year": year, "statistics": [{"value": str(year), "displayName": "Season"}, {"value": 10, "displayName": "Matches"}]}


class BowlingTests(Base):
    def setUp(self):
        super().setUp()
        c._today = lambda: date(2026, 12, 10)

    def test_overs_notation_is_found_from_the_apis_own_economy_rate(self):
        self.assertEqual(c._overs_notation([bowl_line(2025, 5, 15.3, 100, 3, 6.45)]), "cricket")   # 15 overs 3 balls
        self.assertEqual(c._overs_notation([bowl_line(2025, 5, 15.5, 100, 3, 6.45)]), "decimal")   # 15.5 overs
        self.assertEqual(c._overs_notation([bowl_line(2025, 5, 20.0, 160, 3, 8.0)]), "cricket")   # whole overs: same either way
        self.assertIsNone(c._overs_notation([bowl_line(2025, 5, 15.2, 3, 3, 0.19)]))              # fractional and fits both: undecided
        self.assertIsNone(c._overs_notation([no_bowl(2025)]))

    def test_overs_to_balls(self):
        self.assertEqual(c._overs_to_balls(15.3, "cricket"), 93)
        self.assertEqual(c._overs_to_balls("40.3", "cricket"), 243)
        self.assertIsNone(c._overs_to_balls(10.7, "cricket"))          # 7 balls in an over cannot be
        self.assertEqual(c._overs_to_balls(15.5, "decimal"), 93)

    def test_totals_come_from_totals(self):
        a, b = bowl_line(2025, 10, 40.3, 300, 12, 7.4), bowl_line(2026, 8, 30.0, 200, 5, 6.67)
        r = c.aggregate_bowling([a, b], "cricket")
        self.assertEqual((r["innings"], r["wickets"], r["runs_conceded"]), (18, 17, 500))
        self.assertEqual(r["overs"], "70.3")                            # 423 balls
        self.assertEqual(r["average"], 29.41)                           # 500 / 17
        self.assertEqual(r["economy"], 7.09)                            # 500 / (423 / 6)
        self.assertEqual(r["strike_rate"], 24.9)                        # 423 / 17

    def test_unknown_notation_shows_no_economy_but_keeps_average(self):
        r = c.aggregate_bowling([bowl_line(2025, 10, 40.3, 300, 12, 7.4)], None)
        self.assertIsNone(r["economy"])
        self.assertIsNone(r["strike_rate"])
        self.assertEqual(r["average"], 25.0)

    def test_no_wickets_means_no_average(self):
        self.assertIsNone(c.aggregate_bowling([bowl_line(2025, 3, 10.0, 60, 0, 6.0)], "cricket")["average"])

    def test_years_without_bowling_are_left_out(self):
        self.players["Test Bowler"] = [{"id": "id-bow", "longName": "Test Bowler", "gender": "M"}]
        self.records["id-bow"] = {"id": "id-bow", "summary": [{"format": "T20Is", "batting": [],
                                  "bowling": [no_bowl(2026), bowl_line(2025, 10, 40.3, 300, 12, 7.4), bowl_line(2024, 5, 20.0, 160, 4, 8.0)]}]}
        f = c.player_form(c._candidate(self.players["Test Bowler"][0]))
        d = f["formats"]["T20Is"]
        self.assertEqual(list(d["bowling_by_year"]), [2025])             # 2026 has no bowling, 2024 is outside the window
        self.assertEqual(d["bowling_window"]["wickets"], 12)
        self.assertEqual(d["overs_notation"], "cricket")                  # found from 2025 (2024 was undecided)

    def test_bowling_warnings(self):
        self.players["Test Bowler"] = [{"id": "id-bow", "longName": "Test Bowler", "gender": "M"}]
        self.players["Test Player B"] = [OTHER]
        self.records["id-b"] = OTHER_REC
        self.records["id-bow"] = {"id": "id-bow", "summary": [{"format": "T20Is", "batting": [],
                                  "bowling": [bowl_line(2026, 3, 15.2, 3, 4, 0.19)]}]}
        w = " | ".join(c.compare_players(["Test Bowler", "Test Player B"])["warnings"])
        self.assertIn("Test Bowler: bowled in only 3 T20Is innings in the window: a small sample.", w)
        self.assertIn("Test Bowler: the way overs are written could not be checked", w)

    def test_report_names_the_players_chosen(self):
        import io, contextlib
        self.players["Babar Azam"] = [BABAR]
        self.players["Test Player B"] = [OTHER]
        self.records["id-babar"], self.records["id-b"] = BABAR_REC, OTHER_REC
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c.print_player_comparison(c.compare_players(["Babar Azam", "Test Player B"]))
        out = buf.getvalue()
        self.assertIn("Players chosen", out)
        self.assertIn("Babar Azam | born 1994 | M | teams: DV, PAK | current: DV", out)


class VersionTest(unittest.TestCase):
    def test_version_is_printed_text(self):
        self.assertTrue(isinstance(c.VERSION, str) and c.VERSION)


# ---- the real numbers from the probe_bowling and player-search printouts of 2026-12-13 ----
def real_bowl(year, matches, innings, overs, runs, maidens, wkts, four, five, ten, avg, eco, sr):
    vals = [("Season", f"year {year}"), ("Matches", matches), ("Innings", innings), ("Overs", overs),
            ("Runs Conceded", runs), ("Maidens", maidens), ("Wickets", wkts), ("Four Wicket Hauls", four),
            ("Five Wicket Hauls", five), ("Ten Wicket Hauls", ten), ("Bowling Average", avg),
            ("Economy Rate", eco), ("Bowling Strike Rate", sr)]
    return {"year": year, "statistics": [{"value": v, "displayName": k} for k, v in vals]}


T20_BOWL = [real_bowl(2024, 8, 8, 29.4, 124, 2, 15, 0, 0, 0, 8.26, 4.17, 11.8),
            real_bowl(2025, 13, 11, 41.1, 293, 0, 14, 0, 0, 0, 20.92, 7.11, 17.6),
            real_bowl(2026, 17, 17, 59, 423, 1, 23, 1, 0, 0, 18.39, 7.16, 15.3)]
ODI_BOWL = [real_bowl(2022, 5, 5, 47.2, 205, 4, 13, 0, 1, 0, 15.76, 4.33, 21.8),
            real_bowl(2023, 17, 16, 128.5, 568, 14, 28, 1, 0, 0, 20.28, 4.4, 27.6),
            real_bowl(2026, 2, 2, 19, 76, 0, 2, 0, 0, 0, 38, 4, 57)]
TEST_BOWL = [real_bowl(2024, 13, 26, 357, 1060, 85, 71, 4, 5, 0, 14.92, 2.96, 30.1),
             real_bowl(2025, 8, 14, 243.3, 687, 52, 31, 0, 3, 0, 22.16, 2.82, 47.1),
             real_bowl(2026, 2, 4, 91, 232, 24, 7, 1, 0, 0, 33.14, 2.54, 78)]
BUMRAH = {"id": "id-bumrah", "longName": "Jasprit Bumrah", "gender": "M", "dateOfBirth": 750000000000,
          "teams": [{"id": 1, "abbreviation": "IND", "isCurrent": True}]}
BUMRAH_REC = {"id": "id-bumrah", "longName": "Jasprit Bumrah", "gender": "M",
              "summary": [{"format": "T20Is", "batting": [], "bowling": T20_BOWL},
                          {"format": "ODIs", "batting": [], "bowling": ODI_BOWL},
                          {"format": "Tests", "batting": [], "bowling": TEST_BOWL}]}


def cand(pid, name, gender, born_ms, teams, current):
    return {"id": pid, "longName": name, "gender": gender, "dateOfBirth": born_ms,
            "teams": [{"abbreviation": t, "isCurrent": t in current} for t in teams]}


AFRIDI_SEARCH = [cand("cd60bb54", "Shaheen Shah Afridi", "M", 949000000000, ["PAK", "BH", "LQ"], ["PAK", "LQ"]),
                 cand("3430691f", "Shahid Afridi", "M", 330000000000, ["PAK", "AL"], []),
                 cand("55667594", "Shahid Afridi", "M", 950000000000, ["UGA", "GER"], []),
                 cand("ee08a475", "Shahzeb Afridi", "M", 990000000000, ["QAT"], []),
                 cand("c1d932de", "Shaheen", "F", None, ["MUM-W"], []),
                 cand("21db5d5c", "Shaheen", "M", 860000000000, ["KHOST"], []),
                 cand("e5b5b0d7", "Shoaib Afridi", "M", 1180000000000, ["HHKA"], []),
                 cand("bb0a600a", "Musa Shaheen", "M", 1080000000000, ["DEN"], [])]
SHAHEEN_REC = {"id": "cd60bb54", "longName": "Shaheen Shah Afridi", "gender": "M",     # numbers below are made up
               "summary": [{"format": "T20Is", "batting": [],
                            "bowling": [real_bowl(2026, 10, 10, 36.0, 270, 0, 12, 0, 0, 0, 22.5, 7.5, 18)]}]}


class RealBowlerTests(Base):
    def setUp(self):
        super().setUp()
        c._today = lambda: date(2026, 12, 13)
        self.players["Jasprit Bumrah"] = [BUMRAH]
        self.players["Shaheen Afridi"] = AFRIDI_SEARCH
        self.records["id-bumrah"], self.records["cd60bb54"] = BUMRAH_REC, SHAHEEN_REC

    def test_one_format_alone_cannot_decide_but_all_formats_together_can(self):
        # The API cuts economy to 2 decimals, so exact matching can tell the two ways apart.
        # 2022 ODI: cricket gives 4.3310 (cut: 4.33, as shown), decimal gives 4.3432 (4.34, not shown).
        self.assertEqual(c._overs_notation(ODI_BOWL), "cricket")
        self.assertIsNone(c._overs_notation([TEST_BOWL[1]]))               # 2025 Test line alone: both ways give 2.82
        self.assertEqual(c._overs_notation(T20_BOWL + ODI_BOWL + TEST_BOWL), "cricket")

    def test_whole_overs_need_no_decision(self):
        one = [real_bowl(2025, 1, 1, 3, 9, 0, 0, 0, 0, 0, None, None, None)]
        self.assertEqual(c._overs_notation(one), "cricket")
        self.assertEqual(c.aggregate_bowling(one, c._overs_notation(one))["economy"], 3.0)

    def test_one_odd_overs_value_cannot_decide_alone_but_an_earlier_player_can_teach_us(self):
        odd = [real_bowl(2025, 1, 1, 0.4, 4, 0, 0, 0, 0, 0, None, None, None)]
        self.assertIsNone(c._overs_notation(odd))                          # nothing learned yet
        c._overs_notation(T20_BOWL + ODI_BOWL + TEST_BOWL)                 # a real bowler teaches: cricket
        self.assertEqual(c._overs_notation(odd), "cricket")

    def test_what_was_learned_survives_a_restart(self):
        odd = [real_bowl(2025, 1, 1, 0.4, 4, 0, 0, 0, 0, 0, None, None, None)]
        c._overs_notation(T20_BOWL + ODI_BOWL + TEST_BOWL)
        c.reset_state(cache_file=c.CACHE_FILE, keep_cache=True)            # new session, cache file kept
        self.assertEqual(c._overs_notation(odd), "cricket")
        c.reset_state(cache_file=os.path.join(self.tmp, "fresh.json"))      # a different, empty cache
        self.assertIsNone(c._overs_notation(odd))

    def test_our_economy_matches_the_apis_own_economy(self):
        for e in T20_BOWL + ODI_BOWL + TEST_BOWL:
            ours = c.aggregate_bowling([e], "cricket")["economy"]
            self.assertAlmostEqual(ours, c._stats(e)["Economy Rate"], delta=0.02)

    def test_windows_for_the_real_bowler(self):
        f = c.player_form(c._candidate(BUMRAH))["formats"]
        t20 = f["T20Is"]["bowling_window"]
        self.assertEqual((t20["innings"], t20["wickets"], t20["runs_conceded"], t20["overs"]), (28, 37, 716, "100.1"))
        self.assertEqual((t20["average"], t20["economy"], t20["strike_rate"]), (19.35, 7.15, 16.2))
        odi = f["ODIs"]["bowling_window"]                                  # only 2026: nothing in 2025
        self.assertEqual((odi["overs"], odi["economy"], odi["strike_rate"], odi["average"]), ("19.0", 4.0, 57.0, 38.0))
        test = f["Tests"]["bowling_window"]
        self.assertEqual((test["innings"], test["wickets"], test["runs_conceded"], test["maidens"], test["overs"]),
                         (18, 38, 919, 76, "334.3"))
        self.assertEqual((test["average"], test["economy"], test["strike_rate"]), (24.18, 2.75, 52.8))
        self.assertEqual((test["four_wicket_hauls"], test["five_wicket_hauls"]), (1, 3))

    def test_two_year_average_is_not_the_mean_of_yearly_averages(self):
        tests = c.player_form(c._candidate(BUMRAH))["formats"]["Tests"]["bowling_window"]
        self.assertNotAlmostEqual(tests["average"], (22.16 + 33.14) / 2, delta=1)      # 24.18, not 27.65

    def test_shaheen_afridi_is_found_by_his_words(self):
        r = c.resolve_player("Shaheen Afridi")
        self.assertEqual(r["player"]["name"], "Shaheen Shah Afridi")
        self.assertEqual(r["player"]["born"], 2000)

    def test_real_ambiguities_are_still_asked_about(self):
        self.players["Shahid Afridi"], self.players["Shaheen"], self.players["Afridi"] = AFRIDI_SEARCH, AFRIDI_SEARCH, AFRIDI_SEARCH
        two = c.resolve_player("Shahid Afridi")                           # two real players with this exact name
        self.assertEqual(len(two["ambiguous"]), 2)
        self.assertEqual(len(c.resolve_player("Shaheen")["ambiguous"]), 2)
        afridis = [x["name"] for x in c.resolve_player("Afridi")["ambiguous"]]
        self.assertNotIn("Musa Shaheen", afridis)                         # the list is narrowed to Afridis
        self.assertEqual(len(afridis), 5)

    def test_whole_comparison_with_the_real_bowler(self):
        res = c.compare_players(["Jasprit Bumrah", "Shaheen Afridi"])
        self.assertNotIn("error", res)
        self.assertEqual([f["player"]["name"] for f in res["players"]], ["Jasprit Bumrah", "Shaheen Shah Afridi"])
        self.assertEqual(res["players"][0]["formats"]["ODIs"]["bowling_window"]["economy"], 4.0)
        self.assertEqual(len(self.calls), 4)

    def test_cost_estimate_uses_the_same_matching(self):
        c.resolve_player("Shaheen Afridi")                                 # saves the search (1 call)
        self.assertEqual(c.estimate_player_comparison_cost(["Shaheen Afridi", "Jasprit Bumrah"]), 1 + 2)

    def test_team_hints_in_brackets(self):
        self.assertEqual(c.split_team_hints(["Shaheen Afridi (Pakistan)", "Jasprit Bumrah"]),
                         (["Shaheen Afridi", "Jasprit Bumrah"], ["Pakistan", None]))
        self.assertEqual(c.split_team_hints(["A", "B"]), (["A", "B"], None))

    def test_readable_message_when_a_player_cannot_be_chosen(self):
        import contextlib, io
        res = {"problem_with": "Afridi", "ambiguous": [c._candidate(p) for p in AFRIDI_SEARCH[:2]]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c.print_player_comparison(res)
        out = buf.getvalue()
        self.assertIn("Could not tell which player 'Afridi' is", out)
        self.assertIn("1. Shaheen Shah Afridi | born 2000", out)
        self.assertIn("players ... vs Afridi (Pakistan)", out)


class PrintingTests(Base):
    def test_bowler_without_batting_still_shows_bowling_and_na(self):
        import contextlib, io
        c._today = lambda: date(2026, 12, 13)
        self.players["Jasprit Bumrah"] = [BUMRAH]
        self.players["Test Player B"] = [OTHER]
        self.records["id-bumrah"], self.records["id-b"] = BUMRAH_REC, OTHER_REC
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c.print_player_comparison(c.compare_players(["Jasprit Bumrah", "Test Player B"]))
        out = buf.getvalue()
        self.assertIn("Jasprit Bumrah: no batting in the window", out)
        self.assertIn("bowling: 28 inns, 37 wkts, 716 runs", out)       # not skipped any more
        c._today = lambda: date(2019, 6, 1)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c.print_preview({"problem_with": "Austra", "ambiguous": [{"name": "Australia", "abbreviation": "AUS", "kind": "senior men's team"}]})
        self.assertIn("Could not tell which team 'Austra' is", buf.getvalue())

    def test_na_label(self):
        self.assertEqual((c._na(None), c._na(0), c._na(4.5)), ("n/a", 0, 4.5))

    def test_team_problem_names_the_team(self):
        r = c.compare_teams("Pakistan", "Austra")
        self.assertEqual(r["problem_with"], "Austra")
        self.assertIn("ambiguous", r)


class QuotaTests(Base):
    def test_429_blocks_then_probes_again(self):
        self.mode = "429"
        self.assertIn("error", c.compare_teams("Pakistan", "India"))
        n = len(self.calls)
        self.assertGreaterEqual(c.quota()["blocked_for_minutes"], 29)
        res = c.compare_teams("Pakistan", "India")
        self.assertIn("retry_in_minutes", res)
        self.assertEqual(len(self.calls), n)                 # blocked: no new attempt
        self.clock.now += 31 * 60                            # the quota has reset by now
        self.mode = "ok"
        res = c.compare_teams("Pakistan", "India")
        self.assertNotIn("error", res)                       # never stuck for ever
        self.assertIsNone(c.quota()["blocked_for_minutes"])

    def test_last_request_blocks_then_recovers(self):
        self.mode = "last"                                   # header says 0 left after this call
        self.assertNotIn("error", c.resolve_team("Zimbabwe"))
        self.assertEqual(c.quota()["remaining"], 0)
        n = len(self.calls)
        self.assertIn("retry_in_minutes", c.resolve_team("Atlantis"))
        self.assertEqual(len(self.calls), n)
        self.clock.now += 31 * 60
        self.mode = "ok"
        self.assertIn("error", c.resolve_team("Atlantis"))   # "team not found": the API was asked again
        self.assertEqual(len(self.calls), n + 1)

    def test_reset_hint_from_api_is_used(self):
        self.mode, self.extra = "429", {"retry-after": "120"}
        c.resolve_team("Atlantis")
        self.assertLessEqual(c.quota()["blocked_for_minutes"], 3)
        self.clock.now += 125
        self.mode = "ok"
        n = len(self.calls)
        c.resolve_team("Atlantis")
        self.assertEqual(len(self.calls), n + 1)

    def test_same_request_from_two_threads_costs_one_call(self):
        self.sleep = 0.2
        out = []
        ts = [threading.Thread(target=lambda: out.append(c.resolve_team("Zimbabwe"))) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(self.n("/teams"), 1)
        self.assertTrue(all("team" in r for r in out))


class HistoryTests(Base):
    def setUp(self):
        super().setUp()
        pak = c.KNOWN_TEAMS["pakistan"]
        self.pak = pak
        home = [PAK[0], PAK[1], G("2026-05-02", "T20", "Pakistan", "Oman", "Series A", "Pakistan won by 5 runs"),
                G("2026-12-20", "T20", "Pakistan", "Oman", "Series B", "", state="Scheduled")]
        away = [PAK[2], PAK[3], PAK[4], G("2026-04-10", "ODI", "Oman", "Pakistan", "Series C", "Oman won by 3 wickets"),
                PAK[0]]                                      # a duplicate id: must be counted once
        self.matches[("homeTeamId", 2026)] = home
        self.matches[("awayTeamId", 2026)] = away
        self.matches[("homeTeamId", 2025)] = [G("2025-12-01", "T20", "Pakistan", "Oman", "Series D", "Pakistan won by 1 run", season=2025)]
        self.matches[("awayTeamId", 2025)] = []

    def test_enough_games_in_one_season(self):
        f = c.team_history(self.pak, 4)
        self.assertEqual(len(self.calls), 2)                 # home + away of this season only
        self.assertEqual(f["standard_games"], 4)
        self.assertEqual(f["excluded_games"], 2)             # the two Sixes between them
        self.assertEqual([g["date"] for g in f["games"]][0], "2026-11-17")
        self.assertNotIn("Scheduled", [g["status"] for g in f["games"]])   # future match left out
        self.assertEqual(sum(1 for g in f["games"] if g["id"] == PAK[0]["id"]), 1)

    def test_reads_last_season_when_needed(self):
        f = c.team_history(self.pak, 10)
        self.assertEqual(len(self.calls), 4)                 # two seasons x home/away
        self.assertEqual(f["standard_games"], 6)
        self.assertTrue(any("only 6 standard" in n for n in f["notes"]))

    def test_pagination(self):
        self.matches[("homeTeamId", 2026)] = [G("2026-01-01", "T20", "Pakistan", "Oman", "L", "Pakistan won by 1 run", gid=f"g{i}") for i in range(150)]
        items, err, _ = c._fetch_matches("homeTeamId", "387", 2026)
        self.assertIsNone(err)
        self.assertEqual((len(items), self.n("/matches")), (150, 2))

    def test_falls_back_to_last_five(self):
        self.mode = "400"
        res = c.compare_teams("Pakistan", "India", games=10)
        self.assertNotIn("error", res)
        notes = " ".join(res["form"][0]["notes"])
        self.assertIn("longer history was not available", notes)
        self.assertEqual(res["form"][0]["source"], "last five games")

    def test_cost_estimate_for_history(self):
        self.assertEqual(c.estimate_team_preview_cost("Pakistan", "India", games=10), 5)   # 2 + 2 + 1

    def test_default_is_ten_games_through_the_history_route(self):
        self.assertEqual(c.DEFAULT_GAMES, 10)
        c.compare_teams("Pakistan", "India")
        self.assertEqual(self.n("/last-five-games"), 0)
        self.assertGreaterEqual(self.n("/matches"), 4)


if __name__ == "__main__":
    unittest.main()
