# Tests for cricket_ui.py. The API and the language model are both fake, so nothing is spent.
#   Run in Colab:   !python -m unittest -v test_cricket_ui
import re
import unittest
from datetime import date

import cricket_agent as a
import cricket_ui as ui
import test_cricket_agent as TA
import test_cricket_data as T

c = T.c


class PaintTests(unittest.TestCase):
    def test_colour_goes_into_every_tag_but_explicit_colours_stay(self):
        out = ui.paint('<div><span style="color:#ff0000">x</span><b>y</b></div>', "#101010")
        self.assertIn('<div style="color:#101010 !important">', out)
        self.assertIn('<span style="color:#ff0000">', out)                  # left alone
        self.assertIn('<b style="color:#101010 !important">', out)

    def test_a_background_colour_is_not_a_text_colour(self):
        out = ui.paint('<span style="background-color:#ffffff">x</span>', "#101010")
        self.assertIn("background-color:#ffffff;color:#101010 !important", out)


class RenderTests(TA.AgentBase):
    def setUp(self):
        super().setUp()
        self.players["Test Player B"] = [T.OTHER]
        self.records["id-b"] = T.OTHER_REC

    def test_team_preview_is_drawn_from_the_real_pipeline(self):
        res = c.compare_teams("Pakistan", "India", games=5)
        out = ui.render_teams(ui.teams_as_tool_data(res))
        self.assertIn("Head to head", out)
        self.assertTrue(re.search(r'cr-num"[^>]*>7<', out))                 # India 7 standard wins
        self.assertGreaterEqual(out.count(">W<"), 2)
        self.assertIn("Show the games", out)
        self.assertIn("Read before you trust the numbers", out)
        self.assertNotIn("<script", out)

    def test_names_from_outside_are_escaped(self):
        res = c.compare_teams("Pakistan", "India", games=5)
        v = a._team_view(res["form"][0])
        v["team"] = "<script>alert(1)</script>"
        out = ui.team_card(v)
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_namesakes_get_a_question_card(self):
        res = c.compare_players(["Shahid Afridi", "Jasprit Bumrah"])
        out = ui.problem_card(res)
        self.assertIn("Which Shahid Afridi did you mean?", out)
        self.assertIn("born 1980", out)
        self.assertIn("born 2000", out)
        self.assertIn("(Pakistan)", out)

    def test_an_error_card_says_what_went_wrong(self):
        out = ui.problem_card({"error": "the daily API quota is finished"})
        self.assertIn("the daily API quota is finished", out)

    def test_a_leader_is_marked_only_when_everyone_has_enough_innings(self):
        c._today = lambda: date(2019, 6, 1)                                 # window 2019 and 2018
        both = ui.render_players(ui.players_as_tool_data(c.compare_players(["Babar Azam", "Test Player B"])))
        self.assertIn('class="best"', both)                                 # 22 and 11 innings: enough
        self.assertIn("52.06", both)
        small = ui.render_players(ui.players_as_tool_data(c.compare_players(["Babar Azam", "Test Player B"], years=1)))
        self.assertNotIn('class="best"', small)                             # 5 innings for one of them

    def test_missing_years_are_explained(self):
        out = ui.render_players(ui.players_as_tool_data(c.compare_players(["Babar Azam", "Test Player B"])))
        self.assertIn("no T20Is batting in 2026 or 2025 (latest year with data: 2019)", out)

    def test_bowling_rows_use_the_real_bowler_numbers(self):
        out = ui.render_players(ui.players_as_tool_data(c.compare_players(["Jasprit Bumrah", "Shaheen Afridi"])))
        self.assertIn("Bowling", out)
        self.assertIn("Economy", out)
        self.assertIn("7.15", out)                                          # Bumrah, T20Is, 2025 + 2026
        self.assertIn("Players chosen", out)

    def test_an_empty_batting_section_is_left_out(self):
        out = ui.render_players(ui.players_as_tool_data(c.compare_players(["Jasprit Bumrah", "Shaheen Afridi"], formats=["T20Is"])))
        self.assertNotIn(">Batting<", out)                                   # nobody has T20Is batting in the window
        self.assertIn(">Bowling<", out)
        c._today = lambda: date(2019, 6, 1)
        both = ui.render_players(ui.players_as_tool_data(c.compare_players(["Babar Azam", "Test Player B"])))
        self.assertIn(">Batting<", both)

    def test_dispatch(self):
        self.assertEqual(ui.render_tool_result("compare_teams", None), "")
        self.assertEqual(ui.render_tool_result("nobody", {"x": 1}), "")
        one = {"player": {"id": "1", "name": "Babar Azam", "born": 1994, "gender": "M", "teams": ["PAK"], "current_teams": []}}
        self.assertIn("Babar Azam", ui.render_tool_result("search_player", one))

    def test_year_lines_and_n_a(self):
        self.assertEqual(ui._fmt(None), "n/a")
        self.assertEqual(ui._fmt(38.0), "38")
        self.assertEqual(ui._fmt(52.06), "52.06")
        self.assertEqual(ui._fmt("97*"), "97*")


class ButtonTests(TA.AgentBase):
    def test_team_buttons(self):
        out, foot = ui.team_run("", "India", "5")
        self.assertIn("Two team names are needed", out)
        self.assertIn("About 3 new API call(s)", ui.team_cost("Pakistan", "India", "5"))
        out, foot = ui.team_run("Pakistan", "India", "5")
        self.assertIn("Head to head", out)
        self.assertEqual(len(self.calls), 3)
        self.assertIn("No new API calls", ui.team_cost("Pakistan", "India", "5"))
        self.assertIn("API calls used in this session: 3", foot)

    def test_player_buttons(self):
        out, _ = ui.players_run("Babar Azam", "", "", "", "All international formats", 2)
        self.assertIn("Two players are needed", out)
        out, _ = ui.players_run("Shahid Afridi", "Jasprit Bumrah", "", "", "All international formats", 2)
        self.assertIn("Which Shahid Afridi did you mean?", out)
        self.assertIn("API call", ui.players_cost("Shahid Afridi (Pakistan)", "Jasprit Bumrah", "", ""))
        self.assertIn("Type at least two", ui.players_cost("Babar Azam", "", "", ""))

    def test_one_format_only(self):
        out, _ = ui.players_run("Jasprit Bumrah", "Shaheen Afridi", "", "", "T20Is", 2)
        self.assertEqual(out.count('style="flex:1 1 100%'), 1)               # one format table

    def test_quota_line(self):
        self.assertIn("API calls used in this session: 0", ui.quota_html())


class AskTests(TA.AgentBase):
    def setUp(self):
        super().setUp()
        ui._asked = 0

    def make(self, script, answer="Here is the comparison."):
        return ui.make_ask(a.build_graph(TA.ScriptedModel(script=script, answer=answer)))

    def test_answer_and_tables_come_together(self):
        ask = self.make([{"name": "compare_players", "args": {"players": ["Jasprit Bumrah", "Shaheen Afridi"]}}])
        text, cards, sid, foot = ask("Compare Bumrah and Shaheen", None)
        self.assertEqual(text, "Here is the comparison.")
        self.assertIn("Players chosen", cards)
        self.assertIn("come straight from the data", cards)
        self.assertTrue(sid)
        text2, _, sid2, _ = ask("and in Tests?", sid)
        self.assertEqual(sid2, sid)                                          # same conversation

    def test_an_unclear_name_shows_the_question_card(self):
        ask = self.make([{"name": "compare_players", "args": {"players": ["Shahid Afridi", "Jasprit Bumrah"]}}],
                        answer="Which Shahid Afridi do you mean?")
        text, cards, _, _ = ask("Compare Shahid Afridi and Bumrah", None)
        self.assertIn("Which Shahid Afridi did you mean?", cards)

    def test_empty_question_limit_and_model_failure(self):
        ask = self.make([])
        self.assertEqual(ask("   ", None)[0], "Please type a question.")
        ui._asked = ui.MAX_AGENT_QUESTIONS
        self.assertIn("question limit", ask("Compare teams", None)[0])
        ui._asked = 0
        original = a.run_agent
        a.run_agent = lambda *args, **kw: (_ for _ in ()).throw(RuntimeError("model is busy"))
        try:
            text = ask("Compare teams", None)[0]
        finally:
            a.run_agent = original
        self.assertIn("model is busy", text)
        self.assertIn("need no AI", text)

    def test_the_screen_builds(self):
        demo = ui.build_ui(a.build_graph(TA.ScriptedModel(script=[])))
        self.assertEqual(type(demo).__name__, "Blocks")


if __name__ == "__main__":
    unittest.main()
