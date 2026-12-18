# Cricket Form Finder

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/rustammanget/cricket-form-agent/blob/main/run_in_colab.ipynb)

An AI agent built with **LangGraph** that compares cricket **teams** and **players** from recent results. You ask in plain words ("Compare Player A and Player B in T20Is", "Preview Team X vs Team Y"). The model chooses a tool, the tool fetches the data, **plain code does all the arithmetic**, and a Gradio screen shows tables drawn from that data.

<!--
Enable these lines after you upload the three screenshots to the repository, by deleting this line and the closing line below:
![Ask the agent](screenshot_agent.png)
![Team preview](screenshot_teams.png)
![Player comparison](screenshot_players.png)
-->

A static picture of the screen with **fictional** teams and players is in [`ui_preview.html`](ui_preview.html). Download it and open it in a browser.

## Why an agent and not a chatbot?

- **The model chooses its tools.** From free text it decides between `compare_teams`, `compare_players` and `search_player`, and fills in their arguments.
- **Numbers come from data, not from the model.** Averages, strike rates, economy rates and tallies are worked out in code from totals. The tables on screen are drawn from the tool results, so even if the model words something badly, the tables stay correct.
- **It asks instead of guessing.** If two players share a name, the agent shows who they are (birth year, teams) and asks which one you mean.
- **It reports the limits of its own data** with numbers ("only 3 standard games", "latest game 22 days ago"), and it refuses to predict a winner or give betting or fantasy advice.

## What it does

- **Team preview:** recent form of two teams (last 5, 10 or 15 standard games each), head to head, formats played, and warnings.
- **Player comparison:** 2 to 4 players, format by format (Tests, ODIs, T20Is), batting and bowling, this year and last year. A value is marked as better only when everyone has at least 10 innings in that skill.
- **Ask the agent:** the same two features through plain questions, with memory of the conversation.
- **Cost check:** each form can show how many API calls it would use, before it uses them.

## How it works

```
Question -> Gradio screen -> LangGraph agent (Gemini) -> tools -> cricket_data.py -> Highlightly Cricket API
                 ^                                                    |
                 +---- tables drawn from the tool results <-----------+
```

| File | Purpose |
| --- | --- |
| `cricket_data.py` | The data layer: every API call is counted, saved and quota-aware. Team and player logic, all arithmetic. No AI model in this file. |
| `cricket_agent.py` | The agent: three tools, the system prompt, the LangGraph graph. |
| `cricket_ui.py` | The Gradio screen (green theme, three tabs, Urdu notes at the bottom). |
| `test_cricket_*.py` | 101 automatic tests (see below). |
| `run_in_colab.ipynb` | One-tap notebook that installs, clones and starts the app. |
| `ui_preview.html` | Static picture of the screen with fictional data. |

## Run it in Google Colab

1. Get a free **Highlightly Cricket API** key at highlightly.net (the free plan allows 100 requests a day) and a **Gemini** API key from Google AI Studio.
2. Click the **Open in Colab** badge above.
3. In Colab, open the key icon (Secrets), add `HIGHLIGHTLY_API_KEY` and `GEMINI_API_KEY`, and switch on notebook access for both.
4. Run the cells in order. The last cell prints a `gradio.live` link. It is public and temporary: **do not share it**, because anyone who has it can spend your API calls.

If your Gemini model name is different, change `MODEL_NAME` at the top of `cricket_agent.py`.

## Spending API calls wisely

The free plan is small, so the data layer is built around saving calls:

| Action | New calls the first time | Asked again |
| --- | --- | --- |
| Team preview, 10 games each | about 5 | 0 |
| Team preview, last 5 games each | about 3 | 0 |
| Two players | about 4 | 0 |

- Saved answers live in `cricket_cache.json` (team ids forever, recent form for 3 to 6 hours, head to head and players for 24 hours). Identical requests, even from two users at once, cost one call.
- The remaining quota is read from the API's own response headers and shown on screen.
- When the quota is finished the app does not stay blocked: it waits until the API's reset hint (or 30 minutes) and then tries again.
- Wrong input (a typo in a command, an empty name) is refused before any call is made.

## Data quirks the code handles

- **Sixes tournaments** (six-a-side exhibition events) are left out of the "standard" counts, and the data labels their matches Test, ODI or T20 at random, so they are found by the tournament name. In one head-to-head, the plain tally was 8-2 but the standard tally was 7-0.
- **Format labels are not fully trusted.** A "Test" that starts and ends on the same day is flagged as doubtful.
- **Averages from totals.** An average over several years is runs divided by dismissals, never an average of yearly averages. A player who was not out in every innings has no average (shown as n/a).
- **Overs.** The API does not say whether `12.4` means 12 overs and 4 balls or 12.4 overs. The code decides from the API's own economy rate (the API cuts it to two decimals, and the code matches that exactly), and it adds overs as balls. If it cannot decide, it shows no economy rate and says so.
- **Namesakes.** "Shaheen Afridi" is matched to "Shaheen Shah Afridi" by words; "Shahid Afridi" has two real players, so the app asks. A country in brackets narrows the search: `Shahid Afridi (Pakistan)`.
- **Yearly totals.** The API gives yearly totals per format, not single innings. "Recent" for players therefore means this year and last year.

## Tests

```
pip install -r requirements.txt
python -m unittest -v
```

The tests use a fake API and a scripted fake model, so they spend nothing and need no keys. They cover the arithmetic, the cache and quota behaviour, name matching, the agent's tools, and the screen. Some fixtures contain a few lines of sample API output (a handful of matches and player lines) so that the tests check real shapes and numbers. No dataset is included in this repository.

## Limitations

- Recent form and yearly totals only: no ball-by-ball detail, no live scores, no odds.
- The free plan allows about 100 calls a day, and a team's "last five games" is a small sample.
- Fielding and bowling beyond the main figures are not compared.
- Tested with fake data and fake models; the live Gemini behaviour can still word things imperfectly. That is why the tables are drawn from data.
- A learning project, not a production service.

## Data source and terms

Data comes from the [Highlightly](https://highlightly.net) Cricket API, used under their terms (highlightly.net/terms). As I read them, storing and displaying the data inside your own app is allowed, passing it on to others as a dataset or API is not, and gambling use is not allowed. So `cricket_cache.json` is git-ignored and must not be published, and this project is **not for betting or fantasy picks**. Please read the terms yourself. This project is not affiliated with Highlightly.

## Ideas for the future

- Fielding and wicket-keeping comparison.
- Match-level scorecards for "last N innings" (costs many calls).
- A confirmed list of national-team players to tell namesakes apart automatically.

## License

MIT
