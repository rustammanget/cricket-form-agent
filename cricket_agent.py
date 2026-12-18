# ============================================================
# Cricket agent: LangGraph + the data layer (cricket_data.py)
# The model chooses the tool and writes the words. Every number comes from code.
# ============================================================
#
# Colab Secrets needed (key icon, notebook access ON): GEMINI_API_KEY, HIGHLIGHTLY_API_KEY
# Both files must be in the same folder: cricket_data.py and cricket_agent.py
# If libraries are missing (separate cell):
#   %pip install -q langgraph langchain-google-genai requests
#
# Try it:
#   %run cricket_agent.py Compare Babar Azam and Virat Kohli
#   %run cricket_agent.py Preview Pakistan vs India
# ============================================================

import json
import sys
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

import cricket_data as cd

VERSION = "2026-12-13 first agent"
MODEL_NAME = "gemini-3.5-flash-lite"       # use the model name that worked for you

MAX_PLAYERS = 4                            # every player costs up to 2 API calls

FORMAT_NAMES = {"t20": "T20Is", "t20i": "T20Is", "t20is": "T20Is", "t20 international": "T20Is",
                "odi": "ODIs", "odis": "ODIs", "one day": "ODIs",
                "test": "Tests", "tests": "Tests", "test match": "Tests"}

BAT_KEYS = ("matches", "innings", "not_outs", "runs", "balls_faced", "average", "strike_rate",
            "high_score", "fifties", "hundreds")
BOWL_KEYS = ("innings", "wickets", "runs_conceded", "overs", "average", "economy", "strike_rate",
             "maidens", "four_wicket_hauls", "five_wicket_hauls")


# ------------------------------------------------------------
# Shrinking results: the model needs the numbers, not every field
# ------------------------------------------------------------
def _dump(obj):
    return json.dumps(obj, ensure_ascii=False)


def _pick(d, keys):
    return {k: d.get(k) for k in keys}


def _games(games, limit):
    rows = []
    for g in games[:limit]:
        row = {"date": g["date"], "format": g["format"], "vs": g["opponent"], "result": g["result"], "event": g["league"]}
        if g["excluded"]:
            row["left_out_of_the_counts"] = g["excluded_reason"]
        if g["label_doubtful"]:
            row["format_label_doubtful"] = True
        rows.append(row)
    return rows


def _team_view(f):
    return {"team": f["team"], "kind": f["team_kind"], "standard_games_used": f["standard_games"],
            "left_out": f["excluded_games"], "form_newest_first": f["form_standard"],
            "results": f["counts_standard"], "formats": f["formats_standard"],
            "latest_game": f["latest_date"], "days_since_latest": f["days_since_latest"],
            "data_age_minutes": f["age_minutes"], "games": _games(f["games"], 16)}


def _h2h_view(h):
    return {"teams": h["teams"], "meetings_found": h["meetings"], "standard_meetings": h["standard_meetings"],
            "standard_tally": h["tally_standard"], "tally_including_left_out_events": h["tally_all"],
            "formats": h["formats_standard"], "date_range": h["dates"], "notes": h["notes"],
            "latest_meetings": _games(h["games"], 6)}


def _player_view(f):
    p = f["player"]
    out = {"name": p["name"], "born": p["born"], "gender": p["gender"], "teams": p["teams"][:6],
           "current_teams": p["current_teams"], "years": f["window_years"],
           "data_age_minutes": f["age_minutes"], "formats": {}}
    for fmt, d in f["formats"].items():
        row = {}
        if d["batting_window"]:
            row["batting_total"] = _pick(d["batting_window"], BAT_KEYS)
            row["batting_by_year"] = {str(y): _pick(v, BAT_KEYS) for y, v in d["batting_by_year"].items()}
        else:
            row["batting_total"] = None
            row["latest_year_with_batting_data"] = d["latest_year_with_data"]
        if d.get("bowling_window"):
            row["bowling_total"] = _pick(d["bowling_window"], BOWL_KEYS)
            row["bowling_by_year"] = {str(y): _pick(v, BOWL_KEYS) for y, v in (d.get("bowling_by_year") or {}).items()}
        out["formats"][fmt] = row
    return out


def _clamp(value, low, high, default):
    try:
        return max(low, min(int(value), high))
    except (TypeError, ValueError):
        return default


def normalise_formats(formats):
    names = []
    for f in formats or []:
        key = str(f).strip().lower()
        if key:
            names.append(FORMAT_NAMES.get(key, str(f).strip()))
    return names or None


# ------------------------------------------------------------
# The tools the model can choose from
# ------------------------------------------------------------
@tool
def compare_teams(team_a: str, team_b: str, games: int = 10) -> str:
    """Preview for two national cricket teams: each team's recent form (win/loss record over its last
    standard games), their head-to-head record, and the limits of the data. It describes recent results
    only and never predicts a winner. games = how many standard games per team (5 to 20, default 10;
    5 uses fewer API calls). If a team name matches several teams the result has 'ambiguous': ask the user."""
    res = cd.compare_teams(team_a, team_b, _clamp(games, 5, 20, 10))
    if "form" not in res:
        return _dump(res)                                    # error, or a team that must be chosen
    return _dump({"team_form": [_team_view(f) for f in res["form"]],
                  "head_to_head": _h2h_view(res["head_to_head"]),
                  "warnings": res["warnings"], "caution": res["caution"],
                  "api_calls_left_today": res["quota"]["remaining"]})


@tool
def compare_players(players: list[str], teams: list[str] = [], formats: list[str] = [], years: int = 2) -> str:
    """Compare 2 to 4 cricketers by their recent yearly batting and bowling totals, format by format
    (Tests, ODIs, T20Is). players = names. teams = optional country for each player, in the same order,
    to tell namesakes apart (use an empty string for no hint). formats = optional, for example ['T20Is'];
    empty means every international format the players share. years = how many calendar years back,
    including this one (1 to 5, default 2). If a name matches several players the result has
    'ambiguous': ask the user which one."""
    names = [p.strip() for p in players if p and p.strip()]
    if not 2 <= len(names) <= MAX_PLAYERS:
        return _dump({"error": f"give between 2 and {MAX_PLAYERS} player names"})
    hints = [(t.strip() or None) if isinstance(t, str) else None for t in teams][:len(names)]
    hints += [None] * (len(names) - len(hints))
    res = cd.compare_players(names, formats=normalise_formats(formats), years=_clamp(years, 1, 5, 2),
                             teams=hints if any(hints) else None)
    if "players" not in res:
        return _dump(res)
    return _dump({"players": [_player_view(f) for f in res["players"]], "formats_compared": res["formats"],
                  "warnings": res["warnings"], "caution": res["caution"],
                  "api_calls_left_today": res["quota"]["remaining"]})


@tool
def search_player(name: str, team: str = "") -> str:
    """Find which cricketer a name refers to. Returns the one match, or a list of candidates with birth year
    and teams so the user can choose. team = optional country, to narrow the search."""
    r = cd.resolve_player(name, team or None)
    return _dump(r)


TOOLS = [compare_teams, compare_players, search_player]

SYSTEM_PROMPT = """You are a cricket stats assistant. Today's date (UTC) is {today}.
You compare national teams and players using ONLY the numbers your tools return.

Rules
1. For any cricket fact (results, form, runs, wickets) call a tool first. Never use your own memory for numbers and
   never invent a statistic. If the question is outside what the tools cover (live scores, betting odds, fantasy picks,
   predicting a winner), say so plainly.
2. Teams: compare_teams. Players: compare_players (2 to 4 players). Use search_player only to show the possible matches
   for one name.
3. If a tool result has "ambiguous", STOP and ask which one the user means. List each option with name, birth year and
   teams, and suggest adding the country, for example "Shahid Afridi (Pakistan)". Do not guess.
4. Call each tool once per question and never repeat the same call. Every real call uses a small daily quota.
5. Always pass on the limits you were given ("warnings", "notes", "left_out"): small samples, left-out Sixes matches,
   different formats, old data. Say them in plain words with their numbers.
6. Do not name a winner and do not give betting or fantasy advice. A preview describes recent form, head to head and
   the differences between the two sides. Say in one short sentence that it is not a prediction.
7. Players: compare format by format. Say who has the better numbers in which measure and give the number of innings.
   Batting numbers of a bowler (or bowling numbers of a batter) from only a few innings are not meaningful: say so.
   A batting average of null means he was not out in every innings.
8. Reply in the language the user wrote in (Urdu or English), in short simple sentences or short lists.
9. If a tool returns an error, explain it simply and stop.
"""


# ------------------------------------------------------------
# The graph (same shape as the flight agent)
# ------------------------------------------------------------
def build_graph(llm, system_prompt=None):
    llm_with_tools = llm.bind_tools(TOOLS)

    def agent_node(state: MessagesState):
        today = datetime.now(timezone.utc).date().isoformat()
        prompt = (system_prompt or SYSTEM_PROMPT).replace("{today}", today)
        return {"messages": [llm_with_tools.invoke([SystemMessage(content=prompt)] + state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=MemorySaver())


def message_text(message):
    content = message.content
    if isinstance(content, list):
        return "\n".join(p if isinstance(p, str) else p.get("text", "")
                         for p in content
                         if isinstance(p, str) or (isinstance(p, dict) and p.get("type") == "text"))
    return content


def run_agent(app, text, thread_id="cricket-1"):
    """-> (the model's words, [{'tool': name, 'data': parsed result}, ...] of this turn)"""
    config = {"configurable": {"thread_id": thread_id}}
    msgs = app.invoke({"messages": [HumanMessage(content=text)]}, config)["messages"]
    last_human = max(i for i, m in enumerate(msgs) if m.type == "human")
    used = []
    for m in msgs[last_human + 1:]:
        if isinstance(m, ToolMessage):
            try:
                data = json.loads(m.content)
            except Exception:
                data = None
            used.append({"tool": m.name, "data": data})
    return message_text(msgs[-1]), used


def main():
    from google.colab import userdata
    from langchain_google_genai import ChatGoogleGenerativeAI
    print("cricket_agent version:", VERSION, "| cricket_data version:", cd.VERSION)
    cd.configure(userdata.get("HIGHLIGHTLY_API_KEY"))
    cd.load_cache()
    llm = ChatGoogleGenerativeAI(model=MODEL_NAME, google_api_key=userdata.get("GEMINI_API_KEY"))
    app = build_graph(llm)
    question = " ".join(sys.argv[1:]).strip() or input("Question: ").strip()
    while question:
        text, used = run_agent(app, question)
        print("\n" + text)
        print("\n[tools used:", ", ".join(u["tool"] for u in used) or "none", "| quota:", cd.quota(), "]")
        question = input("\nAnother question? (empty to stop): ").strip()


if __name__ == "__main__":
    main()
