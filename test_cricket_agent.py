# Tests for cricket_agent.py. The API and the language model are both fake, so nothing is spent.
#   Run in Colab:   !python -m unittest -v test_cricket_agent
import json
import unittest
from datetime import date

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import cricket_agent as a
import test_cricket_data as T

c = T.c


class ScriptedModel(BaseChatModel):
    """Asks for the scripted tool calls on the first step, then answers in words."""
    script: list = []
    answer: str = "Here is the comparison."
    seen_prompts: list = []

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen_prompts.append(messages[0].content)
        if messages[-1].type == "human" and self.script:
            calls = [{"name": s["name"], "args": s["args"], "id": f"call{i}"} for i, s in enumerate(self.script)]
            msg = AIMessage(content="", tool_calls=calls)
        else:
            msg = AIMessage(content=self.answer)
        return ChatResult(generations=[ChatGeneration(message=msg)])


class AgentBase(T.Base):
    def setUp(self):
        super().setUp()
        c._today = lambda: date(2026, 12, 13)
        self.players["Jasprit Bumrah"] = [T.BUMRAH]
        self.players["Shaheen Afridi"] = T.AFRIDI_SEARCH
        self.players["Shahid Afridi"] = T.AFRIDI_SEARCH
        self.players["Babar Azam"] = [T.BABAR]
        self.records["id-bumrah"], self.records["cd60bb54"], self.records["id-babar"] = T.BUMRAH_REC, T.SHAHEEN_REC, T.BABAR_REC

    def tool(self, t, **args):
        return json.loads(t.invoke(args))


class ToolTests(AgentBase):
    def test_team_tool_returns_a_compact_result(self):
        raw = a.compare_teams.invoke({"team_a": "Pakistan", "team_b": "India", "games": 5})
        data = json.loads(raw)
        self.assertLess(len(raw), 8000)                                  # the model gets a short text
        self.assertEqual(data["head_to_head"]["standard_tally"]["India"], 7)
        self.assertEqual(data["head_to_head"]["standard_tally"]["Pakistan"], 0)
        self.assertEqual(data["team_form"][0]["form_newest_first"], "WDW")
        self.assertEqual(data["team_form"][0]["left_out"], 2)
        sixes = [g for g in data["team_form"][0]["games"] if "left_out_of_the_counts" in g]
        self.assertEqual(len(sixes), 2)
        self.assertTrue(any("standard game" in w for w in data["warnings"]))
        self.assertNotIn("team_id", raw)                                 # internal fields stay out

    def test_team_problem_is_passed_on_untouched(self):
        d = self.tool(a.compare_teams, team_a="Austra", team_b="Pakistan")
        self.assertEqual(d["problem_with"], "Austra")
        self.assertEqual(len(d["ambiguous"]), 2)
        self.assertEqual(len(self.calls), 1)                              # only the one lookup

    def test_games_are_kept_inside_the_allowed_range(self):
        self.assertEqual((a._clamp(100, 5, 20, 10), a._clamp(1, 5, 20, 10), a._clamp("abc", 5, 20, 10)), (20, 5, 10))

    def test_player_tool_shows_both_batting_and_bowling(self):
        d = self.tool(a.compare_players, players=["Jasprit Bumrah", "Shaheen Afridi"], formats=["t20"])
        self.assertEqual(d["formats_compared"], ["T20Is"])                # 't20' was understood
        bumrah, shaheen = d["players"]
        self.assertEqual(shaheen["name"], "Shaheen Shah Afridi")
        self.assertEqual(bumrah["formats"]["T20Is"]["bowling_total"]["wickets"], 37)
        self.assertIsNone(bumrah["formats"]["T20Is"]["batting_total"])    # no batting numbers were given
        self.assertEqual(bumrah["formats"]["T20Is"]["bowling_by_year"]["2026"]["wickets"], 23)
        self.assertIn("api_calls_left_today", d)

    def test_player_limits_are_checked_before_any_call(self):
        for names in (["Jasprit Bumrah"], ["A", "B", "C", "D", "E"], ["", " "]):
            self.assertIn("error", self.tool(a.compare_players, players=names))
        self.assertIn("error", self.tool(a.compare_players, players=["Babar Azam", "Babar Azam"]))
        self.assertEqual(len(self.calls), 1)                              # only the same-player check searched, once (the repeat is saved)

    def test_team_hints_are_padded_and_passed_on(self):
        self.players[("Babar Azam", "387")] = [T.BABAR]
        d = self.tool(a.compare_players, players=["Babar Azam", "Jasprit Bumrah"], teams=["Pakistan"])
        self.assertEqual(d["players"][0]["name"], "Babar Azam")
        self.assertIn({"name": "Babar Azam", "teamId": "387"}, [p for path, p in self.calls if path == "/players"])

    def test_player_ambiguity_names_the_player(self):
        d = self.tool(a.compare_players, players=["Shahid Afridi", "Jasprit Bumrah"])
        self.assertEqual(d["problem_with"], "Shahid Afridi")
        self.assertEqual(len(d["ambiguous"]), 2)
        self.assertEqual(len(self.calls), 1)                              # nothing was spent on the second player

    def test_search_tool(self):
        d = self.tool(a.search_player, name="Shahid Afridi")
        self.assertEqual([x["born"] for x in d["ambiguous"]], [1980, 2000])
        d = self.tool(a.search_player, name="Shaheen Afridi")
        self.assertEqual(d["player"]["name"], "Shaheen Shah Afridi")

    def test_format_words(self):
        self.assertEqual(a.normalise_formats(["t20", "ODI", "Test", "Tests"]), ["T20Is", "ODIs", "Tests", "Tests"])
        self.assertIsNone(a.normalise_formats([]))
        self.assertIsNone(a.normalise_formats(["", " "]))


class GraphTests(AgentBase):
    def test_a_whole_question_goes_through_the_graph(self):
        llm = ScriptedModel(script=[{"name": "compare_players", "args": {"players": ["Jasprit Bumrah", "Shaheen Afridi"]}}],
                            answer="Bumrah took 37 T20I wickets in the window.", seen_prompts=[])
        app = a.build_graph(llm)
        text, used = a.run_agent(app, "Compare Bumrah and Shaheen Afridi")
        self.assertEqual(text, "Bumrah took 37 T20I wickets in the window.")
        self.assertEqual([u["tool"] for u in used], ["compare_players"])
        self.assertEqual(used[0]["data"]["players"][1]["name"], "Shaheen Shah Afridi")
        self.assertIn("Today's date (UTC) is", llm.seen_prompts[0])
        self.assertNotIn("{today}", llm.seen_prompts[0])
        self.assertEqual(len(self.calls), 4)

    def test_an_ambiguous_name_is_returned_to_the_model_not_guessed(self):
        llm = ScriptedModel(script=[{"name": "compare_players", "args": {"players": ["Shahid Afridi", "Jasprit Bumrah"]}}],
                            answer="Which Shahid Afridi do you mean?", seen_prompts=[])
        text, used = a.run_agent(a.build_graph(llm), "Compare Shahid Afridi and Bumrah")
        self.assertEqual(used[0]["data"]["problem_with"], "Shahid Afridi")
        self.assertEqual(len(self.calls), 1)

    def test_the_prompt_forbids_the_things_it_should(self):
        p = a.SYSTEM_PROMPT.lower()
        for phrase in ("never use your own memory", "stop and ask", "never repeat the same call",
                       "do not name a winner", "betting", "not a prediction"):
            self.assertIn(phrase.replace("stop and ask", "stop"), p.replace("stop and ask", "stop"))

    def test_two_tools_in_one_step_both_run(self):
        llm = ScriptedModel(script=[{"name": "search_player", "args": {"name": "Babar Azam"}},
                                    {"name": "compare_teams", "args": {"team_a": "Pakistan", "team_b": "India", "games": 5}}],
                            seen_prompts=[])
        _, used = a.run_agent(a.build_graph(llm), "Tell me about Babar and the Pakistan vs India preview")
        self.assertEqual(sorted(u["tool"] for u in used), ["compare_teams", "search_player"])


if __name__ == "__main__":
    unittest.main()
