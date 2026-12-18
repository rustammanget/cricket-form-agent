# ============================================================
# Cricket Form Finder: the screen (Gradio)
# This file is ONLY the screen. Data and arithmetic live in cricket_data.py,
# the AI agent lives in cricket_agent.py. The numbers on screen are drawn
# from the data, never from the AI's words.
# ============================================================
#
# Put these files in the same Colab folder:
#   cricket_data.py   cricket_agent.py   cricket_ui.py
# Colab Secrets (key icon, notebook access ON): HIGHLIGHTLY_API_KEY, GEMINI_API_KEY
#
# Run in a Colab cell:
#   %pip install -q gradio langgraph langchain-google-genai requests
#   %run cricket_ui.py
# Then open the gradio.live link that appears.
# ============================================================

import html
import re
import uuid

import cricket_agent as ca
import cricket_data as cd

VERSION = "2026-12-15 first screen"

# In Google Colab this MUST stay True (Colab cannot open a local page). The link is
# public and temporary: do not share it, because anyone who has it can spend YOUR
# daily API calls and your Gemini quota.
SHARE_LINK = True
MAX_AGENT_QUESTIONS = 30      # safety limit per run for the AI tab
_asked = 0

ENOUGH_INNINGS = 10           # "better value" is marked only when the sample is this big

# ------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------
INK, MUTED = "#10281f", "#4b6358"
TAG = re.compile(r"<(div|span|b|p|h1|h2|h3|td|th|li|ul|ol|summary|small|strong|table|tr|tbody|thead)\b([^>]*)>")


def e(x):
    return html.escape(str(x)) if x is not None else ""


def paint(markup, color):
    """Write the text colour INTO every tag, so the page theme (dark or light) can never
    make it unreadable. A tag that already has a colour of its own is left alone."""
    def fix(m):
        tag, attrs = m.group(1), m.group(2)
        sm = re.search(r'style="([^"]*)"', attrs)
        if sm and re.search(r"(?<![-\w])color:", sm.group(1)):
            return m.group(0)
        if sm:
            attrs = attrs.replace(sm.group(0), f'style="{sm.group(1)};color:{color} !important"')
        else:
            attrs += f' style="color:{color} !important"'
        return f"<{tag}{attrs}>"
    return TAG.sub(fix, markup)


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&family=Noto+Nastaliq+Urdu:wght@400;600&display=swap');
.cr-hero{background:linear-gradient(135deg,#064e3b 0%,#047857 55%,#10b981 100%);border-radius:20px;padding:26px 20px;
  text-align:center;font-family:Inter,system-ui,sans-serif}
.cr-hero h1{margin:0 0 6px;font-size:28px;font-weight:800}
.cr-hero p{margin:0;font-size:15px;opacity:.92}
.cr-wrap{font-family:Inter,system-ui,sans-serif;display:flex;flex-direction:column;gap:12px}
.cr-row{display:flex;flex-wrap:wrap;gap:12px}
.cr-card{flex:1 1 260px;background:#ffffff;border:1px solid #a7f3d0;border-radius:16px;padding:14px 16px;
  box-shadow:0 4px 14px rgba(6,78,59,.12)}
.cr-card h3{margin:0 0 6px;font-size:18px;font-weight:800}
.cr-bar{background:#d1fae5;border-radius:12px;padding:6px 14px;font-weight:800;font-size:16px}
.cr-small{font-size:12.5px}
.cr-badges{display:flex;flex-wrap:wrap;gap:4px;margin:6px 0}
.cr-b{display:inline-block;min-width:26px;text-align:center;border-radius:8px;padding:2px 6px;font-weight:800;font-size:13px}
.cr-tally{display:flex;justify-content:space-around;text-align:center;margin:8px 0}
.cr-tally div{flex:1}
.cr-num{font-size:30px;font-weight:800;line-height:1.1}
.cr-warn{background:#fffbeb;border:1px solid #fcd34d;border-radius:14px;padding:10px 16px}
.cr-err{background:#fef2f2;border:1px solid #fca5a5;border-radius:14px;padding:10px 16px}
.cr-ask{background:#fefce8;border:1px solid #fde047;border-radius:14px;padding:10px 16px}
.cr-scroll{overflow-x:auto}
.cr-t{border-collapse:collapse;width:100%;font-size:13.5px}
.cr-t th{background:#065f46;padding:5px 8px;text-align:left}
.cr-t td{border-bottom:1px solid #d1fae5;padding:4px 8px;vertical-align:top}
.cr-t tr.sub td{background:#ecfdf5;font-weight:800}
.cr-t tr:nth-child(even) td{background:#f6fffa}
.cr-t td.best{background:#bbf7d0 !important;font-weight:800}
details summary{cursor:pointer;font-weight:600;margin-top:6px}
.cr-foot{text-align:center;font-size:12px;font-family:Inter,system-ui,sans-serif}
.cr-note{direction:rtl;text-align:right;font-family:'Noto Nastaliq Urdu',serif;background:#fffbeb;
  border:1px solid #fcd34d;border-radius:16px;padding:14px 18px;line-height:2.6;font-size:17px}
.cr-note h3{margin:0 0 4px;font-size:21px;font-weight:600;font-family:'Noto Nastaliq Urdu',serif}
.cr-note ol{margin:0;padding-right:22px;padding-left:0}
"""

HERO = paint(f"""<style>{CSS}</style>
<div class="cr-hero"><h1>&#127951; Cricket Form Finder</h1>
<p>Compare teams and players from recent results. The numbers come from data, not from guesses.</p></div>""", "#ffffff")

URDU_NOTES = paint("""
<div class="cr-note"><h3>ضروری ہدایات</h3><ol>
<li>یہ حالیہ نتائج اور سالانہ اعداد کا موازنہ ہے، میچ کی پیش گوئی نہیں۔</li>
<li>کھلاڑیوں کے اعداد سال بہ سال کے ہیں (آخری چند اننگز کے نہیں)، اور ڈیٹا دن میں ایک بار اپ ڈیٹ ہوتا ہے۔</li>
<li>کم اننگز والے اعداد پر بھروسا نہ کریں، اور تنبیہات ضرور پڑھیں۔</li>
<li>ہم نام کھلاڑیوں میں ملک قوسین میں لکھیں، مثلاً Shahid Afridi (Pakistan)۔</li>
<li>یہ شرط لگانے یا فینٹسی ٹیم بنانے کے لیے نہیں ہے۔</li>
</ol></div>""", "#78350f")


def quota_html():
    q = cd.quota()
    left = "unknown yet" if q["remaining"] is None else f"{q['remaining']} of {q['limit']}"
    wait = f" | the API is resting for about {q['blocked_for_minutes']} min" if q["blocked_for_minutes"] else ""
    return paint(f'<div class="cr-foot">API calls used in this session: {q["calls_this_session"]} | '
                 f'left today: {e(left)}{e(wait)} | saved answers cost nothing | Data: Highlightly Cricket API</div>', MUTED)


# ------------------------------------------------------------
# Cards: problems first
# ------------------------------------------------------------
def error_card(title, detail=""):
    return paint(f'<div class="cr-wrap"><div class="cr-err"><b>{e(title)}</b>'
                 + (f"<br>{e(detail)}" if detail else "") + "</div></div>", "#7f1d1d")


def ask_card(data):
    cands = data.get("ambiguous") or []
    who = data.get("problem_with")
    head = f"Which {e(who)} did you mean?" if who else "Which one did you mean?"
    items = []
    for i, c in enumerate(cands[:6], 1):
        if "born" in c:                                          # a player
            bits = [f"born {c['born']}" if c.get("born") else "birth year unknown", c.get("gender") or "",
                    "teams: " + (", ".join(c["teams"][:6]) or "none"),
                    "current: " + (", ".join(c.get("current_teams") or []) or "none")]
            items.append(f"<li><b>{e(c['name'])}</b> | " + " | ".join(e(b) for b in bits if b) + "</li>")
        else:                                                    # a team
            items.append(f"<li><b>{e(c['name'])}</b> ({e(c.get('abbreviation'))}) | {e(c.get('kind'))}</li>")
    tip = ("Add the country in brackets, for example <b>Shahid Afridi (Pakistan)</b>." if who else
           "Use the exact team name, for example <b>Pakistan</b> or <b>Pakistan Women</b>.")
    return paint(f'<div class="cr-wrap"><div class="cr-ask"><b>{head}</b><ol>{"".join(items)}</ol>{tip}</div></div>', "#713f12")


def problem_card(data):
    if data.get("ambiguous"):
        return ask_card(data)
    return error_card("Could not get the data.", data.get("error") or data.get("message") or "")


def warnings_card(warnings, caution):
    items = "".join(f"<li>{e(w)}</li>" for w in warnings)
    body = (f"<b>Read before you trust the numbers</b><ul>{items}</ul>" if items else "")
    return paint(f'<div class="cr-warn">{body}<div class="cr-small">{e(caution)}</div></div>', "#78350f")


# ------------------------------------------------------------
# Team preview
# ------------------------------------------------------------
BADGE = {"W": "#16a34a", "L": "#dc2626", "D": "#d97706", "T": "#6b7280", "NR": "#6b7280", "?": "#9ca3af"}


def badges(form):
    return "".join(f'<span class="cr-b" style="background:{BADGE.get(r, "#9ca3af")};color:#ffffff !important">{e(r)}</span>'
                   for r in re.findall(r"NR|[WLDT?]", form or ""))


def games_table(rows):
    body = []
    for g in rows:
        flags = []
        if g.get("left_out_of_the_counts"):
            flags.append("left out: " + g["left_out_of_the_counts"])
        if g.get("format_label_doubtful"):
            flags.append("format label doubtful")
        body.append("<tr>" + "".join(f"<td>{c}</td>" for c in (
            e(g["date"]), e(g["format"]),
            f'<span class="cr-b" style="background:{BADGE.get(g["result"], "#9ca3af")};color:#ffffff !important">{e(g["result"])}</span>',
            e(g["vs"]), e(g["event"]) + (f' <span class="cr-small">({e("; ".join(flags))})</span>' if flags else ""))) + "</tr>")
    return ('<div class="cr-scroll"><table class="cr-t"><thead><tr><th style="color:#ffffff !important">Date</th><th style="color:#ffffff !important">Format</th><th style="color:#ffffff !important">Result</th>'
            f'<th style="color:#ffffff !important">Opponent</th><th style="color:#ffffff !important">Event</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def team_card(v):
    res = " &middot; ".join(f"{e(k)} {n}" for k, n in sorted(v["results"].items(), key=lambda kv: -kv[1]))
    fmts = " &middot; ".join(f"{e(k)}&times;{n}" for k, n in sorted(v["formats"].items(), key=lambda kv: -kv[1])) or "none"
    kind = "" if v["kind"] == "senior men's team" else f' <span class="cr-small">({e(v["kind"])})</span>'
    latest = (f"Latest game: {e(v['latest_game'])} ({v['days_since_latest']} days ago)"
              if v.get("latest_game") and v.get("days_since_latest") is not None else "")
    left = (f'<div class="cr-small">{v["left_out"]} other game(s) (for example Sixes) left out of these counts.</div>'
            if v["left_out"] else "")
    age = f' | data age {v["data_age_minutes"]} min' if v.get("data_age_minutes") is not None else ""
    return paint(f'''<div class="cr-card"><h3>{e(v["team"])}{kind}</h3>
<div class="cr-small">Recent form, newest first ({v["standard_games_used"]} standard games)</div>
<div class="cr-badges">{badges(v["form_newest_first"])}</div>
<div>{res}</div><div class="cr-small">Formats: {fmts}</div>{left}
<div class="cr-small">{latest}{e(age)}</div>
<details><summary>Show the games</summary>{games_table(v["games"])}</details></div>''', INK)


def h2h_card(h):
    a, b = h["teams"]
    t, allt = h["standard_tally"], h["tally_including_left_out_events"]
    other = t.get("draws", 0) + t.get("ties", 0) + t.get("other", 0)
    fmts = " &middot; ".join(f"{e(k)}&times;{n}" for k, n in sorted(h["formats"].items(), key=lambda kv: -kv[1])) or "none"
    rng = f"{e(h['date_range'][0])} to {e(h['date_range'][1])}" if h.get("date_range") else ""
    notes = "".join(f'<div class="cr-small">{e(n)}</div>' for n in h.get("notes", []))
    return paint(f'''<div class="cr-card"><h3>Head to head</h3>
<div class="cr-small">Standard matches only ({h["standard_meetings"]} of {h["meetings_found"]} found, {rng})</div>
<div class="cr-tally"><div><div class="cr-num">{t.get(a, 0)}</div><div>{e(a)}</div></div>
<div><div class="cr-num">{other}</div><div>draws / other</div></div>
<div><div class="cr-num">{t.get(b, 0)}</div><div>{e(b)}</div></div></div>
<div class="cr-small">Counting the left-out events too: {e(a)} {allt.get(a, 0)}, {e(b)} {allt.get(b, 0)}.</div>
<div class="cr-small">Formats: {fmts}</div>{notes}
<details><summary>Latest meetings</summary>{games_table(h["latest_meetings"])}</details></div>''', INK)


def render_teams(d):
    cards = "".join(team_card(v) for v in d["team_form"]) + h2h_card(d["head_to_head"])
    return f'<div class="cr-wrap"><div class="cr-row">{cards}</div>{warnings_card(d["warnings"], d["caution"])}</div>'


# ------------------------------------------------------------
# Player comparison
# ------------------------------------------------------------
BAT_ROWS = [("Matches", "matches", None), ("Innings", "innings", None), ("Runs", "runs", None),
            ("Average", "average", "high"), ("Strike rate", "strike_rate", "high"), ("High score", "high_score", None),
            ("50s", "fifties", None), ("100s", "hundreds", None)]
BOWL_ROWS = [("Bowling innings", "innings", None), ("Wickets", "wickets", None), ("Average", "average", "low"),
             ("Economy", "economy", "low"), ("Strike rate (balls per wicket)", "strike_rate", "low"),
             ("5-wicket hauls", "five_wicket_hauls", None)]


def _fmt(v):
    if v is None:
        return "n/a"
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else e(v)


def _section_rows(title, totals, rows, ncols):
    out = [f'<tr class="sub"><td colspan="{ncols + 1}">{title}</td></tr>']
    for label, key, better in rows:
        vals = [(t or {}).get(key) if t else None for t in totals]
        cells = [("&mdash;" if t is None else _fmt(v)) for t, v in zip(totals, vals)]
        best = None
        if better:                                              # mark a leader only when samples are big enough
            ok = [(i, v) for i, (t, v) in enumerate(zip(totals, vals))
                  if t and v is not None and t["innings"] >= ENOUGH_INNINGS]
            if len(ok) >= 2:
                target = (max if better == "high" else min)(v for _, v in ok)
                winners = [i for i, v in ok if v == target]
                best = winners[0] if len(winners) == 1 else None
        tds = "".join(f'<td class="best">{c}</td>' if i == best else f"<td>{c}</td>" for i, c in enumerate(cells))
        out.append(f"<tr><td>{e(label)}</td>{tds}</tr>")
    return "".join(out)


def year_lines(p, fmt):
    d = p["formats"].get(fmt) or {}
    lines = []
    for y, b in sorted((d.get("batting_by_year") or {}).items(), reverse=True):
        lines.append(f"{e(y)} batting: {b['runs']} runs in {b['innings']} inns, avg {_fmt(b['average'])}, SR {_fmt(b['strike_rate'])}")
    for y, b in sorted((d.get("bowling_by_year") or {}).items(), reverse=True):
        lines.append(f"{e(y)} bowling: {b['wickets']} wkts in {b['innings']} inns, avg {_fmt(b['average'])}, econ {_fmt(b['economy'])}")
    return "".join(f"<div class='cr-small'>{x}</div>" for x in lines) or "<div class='cr-small'>no yearly lines</div>"


def player_chosen_card(p):
    born = f"born {e(p['born'])}" if p.get("born") else "birth year unknown"
    return paint(f'''<div class="cr-card"><h3>{e(p["name"])}</h3>
<div class="cr-small">{born} | {e(p.get("gender") or "")}</div>
<div class="cr-small">Teams: {e(", ".join(p["teams"]) or "none")}</div>
<div class="cr-small">Current: {e(", ".join(p.get("current_teams") or []) or "none")}</div></div>''', INK)


def render_players(d):
    pl = d["players"]
    out = ['<div class="cr-wrap"><div class="cr-bar" style="color:#065f46 !important">Players chosen '
           '(check that these are the ones you meant)</div>',
           f'<div class="cr-row">{"".join(player_chosen_card(p) for p in pl)}</div>']
    for fmt in d["formats_compared"]:
        parts = [p["formats"].get(fmt) or {} for p in pl]
        bats = [x.get("batting_total") for x in parts]
        bowls = [x.get("bowling_total") for x in parts]
        head = "".join(f"<th style=\"color:#ffffff !important\">{e(p['name'])}</th>" for p in pl)
        rows = ""
        if any(bats):                                           # an all-empty section is only noise
            rows += _section_rows("Batting", bats, BAT_ROWS, len(pl))
        if any(bowls):
            rows += _section_rows("Bowling", bowls, BOWL_ROWS, len(pl))
        if not rows:
            rows = f'<tr><td colspan="{len(pl) + 1}">No batting or bowling in these years.</td></tr>'
        notes = "".join(f'<div class="cr-small">{e(p["name"])}: no {e(fmt)} batting in {e(" or ".join(map(str, p["years"])))}'
                        + (f' (latest year with data: {x["latest_year_with_batting_data"]})' if x.get("latest_year_with_batting_data") else "")
                        + "</div>" for p, x in zip(pl, parts) if x.get("batting_total") is None)
        years = "".join(f"<div><b>{e(p['name'])}</b>{year_lines(p, fmt)}</div>" for p in pl)
        out.append(paint(f'''<div class="cr-card" style="flex:1 1 100%"><h3>{e(fmt)} <span class="cr-small">(years {e(", ".join(map(str, pl[0]["years"])))})</span></h3>
<div class="cr-scroll"><table class="cr-t"><thead><tr><th style="color:#ffffff !important">Measure</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>
<div class="cr-small">Green = the better value, marked only when everyone has at least {ENOUGH_INNINGS} innings in that skill.</div>{notes}
<details><summary>Year by year</summary>{years}</details></div>''', INK))
    out.append(warnings_card(d["warnings"], d["caution"]))
    return "".join(out) + "</div>"


def render_search(d):
    p = d["player"]
    return (f'<div class="cr-wrap"><div class="cr-row">{player_chosen_card({"name": p["name"], "born": p["born"], "gender": p["gender"], "teams": p["teams"], "current_teams": p["current_teams"]})}</div></div>')


def render_tool_result(tool, data):
    """One tool result (as the agent's tools return it) -> a card, or '' if there is nothing to draw."""
    if not isinstance(data, dict):
        return ""
    if data.get("error") or data.get("ambiguous"):
        return problem_card(data)
    if tool == "compare_teams" and "team_form" in data:
        return render_teams(data)
    if tool == "compare_players" and "players" in data:
        return render_players(data)
    if tool == "search_player" and "player" in data:
        return render_search(data)
    return ""


# ------------------------------------------------------------
# What the buttons do
# ------------------------------------------------------------
def teams_as_tool_data(res):
    return {"team_form": [ca._team_view(f) for f in res["form"]], "head_to_head": ca._h2h_view(res["head_to_head"]),
            "warnings": res["warnings"], "caution": res["caution"]}


def players_as_tool_data(res):
    return {"players": [ca._player_view(f) for f in res["players"]], "formats_compared": res["formats"],
            "warnings": res["warnings"], "caution": res["caution"]}


FORMAT_CHOICES = {"All international formats": None, "T20Is": ["T20Is"], "ODIs": ["ODIs"], "Tests": ["Tests"]}


def _cost_text(n):
    return (f"About {n} new API call(s) would be used." if n else
            "No new API calls: everything needed is already saved.")


def _player_input(boxes):
    names = [b.strip() for b in boxes if b and b.strip()]
    return cd.split_team_hints(names)


def team_cost(a, b, games):
    if not (a or "").strip() or not (b or "").strip():
        return "Type both team names first."
    return _cost_text(cd.estimate_team_preview_cost(a.strip(), b.strip(), int(games)))


def team_run(a, b, games):
    if not (a or "").strip() or not (b or "").strip():
        return error_card("Two team names are needed", "For example Pakistan and India."), quota_html()
    try:
        res = cd.compare_teams(a.strip(), b.strip(), int(games))
    except Exception as ex:
        return error_card("Something went wrong.", ex), quota_html()
    if "form" not in res:
        return problem_card(res), quota_html()
    return render_teams(teams_as_tool_data(res)), quota_html()


def players_cost(p1, p2, p3, p4):
    names, teams = _player_input([p1, p2, p3, p4])
    if len(names) < 2:
        return "Type at least two players first."
    return _cost_text(cd.estimate_player_comparison_cost(names, teams))


def players_run(p1, p2, p3, p4, fmt, years):
    names, teams = _player_input([p1, p2, p3, p4])
    if len(names) < 2:
        return error_card("Two players are needed", "Fill at least the first two boxes."), quota_html()
    try:
        res = cd.compare_players(names, formats=FORMAT_CHOICES.get(fmt), years=int(years), teams=teams)
    except Exception as ex:
        return error_card("Something went wrong.", ex), quota_html()
    if "players" not in res:
        return problem_card(res), quota_html()
    return render_players(players_as_tool_data(res)), quota_html()


def make_ask(app):
    def ask(question, sid):
        global _asked
        sid = sid or uuid.uuid4().hex
        q = (question or "").strip()
        if not q:
            return "Please type a question.", "", sid, quota_html()
        if _asked >= MAX_AGENT_QUESTIONS:
            return ("The question limit for this run is reached. Restart the app, or use the other two tabs "
                    "(they need no AI)."), "", sid, quota_html()
        _asked += 1
        try:
            text, used = ca.run_agent(app, q, thread_id=sid)
        except Exception as ex:
            return (f"The AI model could not answer ({ex}). Try again in a minute, or use the other two tabs, "
                    "which need no AI."), "", sid, quota_html()
        cards, seen = [], set()
        for u in used:
            card = render_tool_result(u["tool"], u["data"])
            if card and card not in seen:
                seen.add(card)
                cards.append(card)
        note = (paint('<div class="cr-small">The tables below come straight from the data. '
                      'If the AI\'s words and the tables ever disagree, trust the tables.</div>', MUTED)
                if cards else "")
        return text, note + "".join(cards), sid, quota_html()
    return ask


def clear_chat():
    return "", "", "", None, quota_html()


# ------------------------------------------------------------
# The screen
# ------------------------------------------------------------
def build_ui(app):
    import gradio as gr

    with gr.Blocks(title="Cricket Form Finder") as demo:
        gr.HTML(HERO)
        with gr.Tabs():
            with gr.Tab("Ask the agent"):
                sid = gr.State(None)
                q = gr.Textbox(label="Your question", lines=2,
                               placeholder="e.g. Compare Babar Azam and Virat Kohli in ODIs")
                with gr.Row():
                    ask_btn = gr.Button("Ask", variant="primary")
                    clear_btn = gr.Button("New conversation")
                gr.Examples(examples=[["Compare Babar Azam and Virat Kohli"], ["Preview Pakistan vs India"],
                                      ["Compare Shaheen Afridi and Jasprit Bumrah in T20Is"],
                                      ["Compare Shahid Afridi (Pakistan) and Jasprit Bumrah"],
                                      ["Who will win Pakistan vs India?"]],
                            inputs=q, cache_examples=False)
                answer = gr.Markdown()
                cards = gr.HTML()
            with gr.Tab("Team preview"):
                with gr.Row():
                    ta = gr.Textbox(label="Team 1", placeholder="e.g. Pakistan", lines=1, max_lines=1)
                    tb = gr.Textbox(label="Team 2", placeholder="e.g. India", lines=1, max_lines=1)
                tg = gr.Dropdown(choices=["5", "10", "15"], value="10", label="Standard games per team (5 uses fewer API calls)")
                with gr.Row():
                    t_cost = gr.Button("Check the cost first")
                    t_run = gr.Button("Compare teams", variant="primary")
                t_cost_out = gr.Markdown()
                t_out = gr.HTML()
            with gr.Tab("Player comparison"):
                gr.Markdown("Add a country in brackets to tell namesakes apart, for example **Shahid Afridi (Pakistan)**.")
                p1 = gr.Textbox(label="Player 1", placeholder="e.g. Babar Azam", lines=1, max_lines=1)
                p2 = gr.Textbox(label="Player 2", placeholder="e.g. Virat Kohli", lines=1, max_lines=1)
                p3 = gr.Textbox(label="Player 3 (optional)", lines=1, max_lines=1)
                p4 = gr.Textbox(label="Player 4 (optional)", lines=1, max_lines=1)
                pf = gr.Dropdown(choices=list(FORMAT_CHOICES), value="All international formats", label="Format")
                py = gr.Slider(minimum=1, maximum=5, step=1, value=2, label="Years (this year and back)")
                with gr.Row():
                    p_cost = gr.Button("Check the cost first")
                    p_run = gr.Button("Compare players", variant="primary")
                p_cost_out = gr.Markdown()
                p_out = gr.HTML()
        foot = gr.HTML(quota_html())
        gr.HTML(URDU_NOTES)

        ask = make_ask(app)
        ask_btn.click(ask, [q, sid], [answer, cards, sid, foot])
        q.submit(ask, [q, sid], [answer, cards, sid, foot])
        clear_btn.click(clear_chat, None, [q, answer, cards, sid, foot])
        t_cost.click(team_cost, [ta, tb, tg], t_cost_out)
        t_run.click(team_run, [ta, tb, tg], [t_out, foot])
        p_cost.click(players_cost, [p1, p2, p3, p4], p_cost_out)
        p_run.click(players_run, [p1, p2, p3, p4, pf, py], [p_out, foot])
    return demo


def main():
    from google.colab import userdata
    from langchain_google_genai import ChatGoogleGenerativeAI
    print("cricket_ui:", VERSION, "| cricket_agent:", ca.VERSION, "| cricket_data:", cd.VERSION)
    cd.configure(userdata.get("HIGHLIGHTLY_API_KEY"))
    cd.load_cache()
    llm = ChatGoogleGenerativeAI(model=ca.MODEL_NAME, google_api_key=userdata.get("GEMINI_API_KEY"))
    build_ui(ca.build_graph(llm)).launch(share=SHARE_LINK, debug=False)


if __name__ == "__main__":
    main()
