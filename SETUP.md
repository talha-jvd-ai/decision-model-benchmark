# Setup guide

Everything you need to run the benchmark on your computer, see it in the web demo, and put the demo online behind a password for free.

## 1. What you need

| Item | Notes |
|---|---|
| Python 3.12 or later | `python3 --version` |
| Node.js 22 or later | Only to build the web UI. `node --version` |
| Git | To pull the code |
| OpenAI API key | Used by the baseline LLM, OpenAI Decisions and the follow-up rewrite |
| TypeSafe API key | Used by Jev 1.14 |
| Cloudflare account ID and Workers AI token | Used by Clef-flash. Cloudflare dashboard, AI, Workers AI, Use REST API, Create a Workers AI API Token. The account ID is on the same page |
| Render account | Only for the online demo. Free plan, sign in with GitHub |

## 2. Get the code

```bash
git clone https://github.com/talha-jvd-ai/decision-model-benchmark.git
cd decision-model-benchmark
git checkout feat/decision-model-poc
```

## 3. Install

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest -q                          # 66 tests, no keys or network needed
```

## 4. Add your keys

```bash
cp .env.example .env
```

Open `.env` and fill in:

| Variable | Value |
|---|---|
| `OPENAI_API_KEY` | Your OpenAI key |
| `TYPESAFE_API_KEY` | Your TypeSafe key |
| `CLOUDFLARE_ACCOUNT_ID` | Your Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | The Workers AI token |
| `APP_PASSWORD` | Any password for the web demo |
| `SESSION_SECRET` | A long random string. Create one with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `LIVE_CALLS_PER_DAY` | Daily cap on paid calls from the web demo. 300 is the default |

`.env` is in `.gitignore`, so it never reaches GitHub. Then check:

```bash
dmb check
```

Every setup should say `ready`. A setup that says `missing` names the variable it still needs.

## 5. First live calls

Send one message to all four setups:

```bash
dmb ask "Vegan gummies under \$20"
dmb ask "Which one is the cheapest?" --history "user: Do you have magnesium glycinate?" "assistant: Yes, three of them."
```

Each setup prints its action, route, confidence, flags, filters, latency and cost. If one shows an error, run it again with `--json` and send me the output; the first real responses are the one thing the tests could not cover.

Useful options: `--setups jev,clef_flash` to pick setups, `--fresh` to skip saved answers.

## 6. Run the benchmark

Start small, then run everything:

```bash
dmb eval --limit 5                 # 5 questions on every setup, a quick check
dmb eval                           # all 80 questions, with the stability check
```

What it costs, roughly: about 560 decision calls and 80 baseline calls of 1,000 to 2,000 input tokens each. At the listed prices that is well under one US dollar for a full run, and Clef-flash fits inside the Cloudflare free daily allowance. Every response is saved in `data/cache/`, so running again costs nothing unless you add `--fresh`.

Results go to `data/results/`:

| File | What it holds |
|---|---|
| `report.md` | Recommendation, summary table, calibration and every wrong answer |
| `summary.csv` | The summary table, for a spreadsheet |
| `items.csv` | One row per setup and question with every field check |
| `latest.json` | The raw predictions, read by the web demo |

Other useful commands:

```bash
dmb eval --setups jev              # rerun one setup; the others keep their results
dmb eval --category safety         # only one category
dmb report                         # rescore after changing thresholds in config/settings.yaml, no calls
dmb validate                       # check the test set after editing labels
```

## 7. Open the web demo on your computer

Build the UI once, then start the server:

```bash
cd web
npm ci
npm run build
cd ..
dmb serve
```

Open http://localhost:8000 and log in with `APP_PASSWORD`.

For UI work with instant reloads, use two terminals instead:

```bash
dmb serve --reload                 # terminal 1, the API on port 8000
cd web && npm run dev              # terminal 2, open http://localhost:5173
```

## 8. Put the demo online (Render, free)

1. **Commit the results** so the online demo shows them. The keys stay out of git.

   ```bash
   git add data/results/latest.json data/results/report.md data/results/summary.csv data/results/items.csv
   git commit -m "Benchmark results"
   git push
   ```

2. In the Render dashboard choose **New**, then **Blueprint**, and connect the GitHub repository. If Render cannot see it, allow Render access to the repository in its GitHub settings.

3. Name the Blueprint and pick the branch (`feat/decision-model-poc`, or `main` once merged). Render reads `render.yaml` from the repository root.

4. Render asks for the secret values: `APP_PASSWORD`, `OPENAI_API_KEY`, `TYPESAFE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. `SESSION_SECRET` is generated for you. Click **Deploy Blueprint**.

5. The first build takes a few minutes. When it shows **Live**, open the address Render gives you (something like `https://router-bench.onrender.com`) and log in.

After that, every push to the branch deploys again by itself. To change a key or the password later, open the service in Render, then **Environment**, edit the value and save; Render restarts the service.

Things to know about the free plan:

- The service sleeps after 15 minutes without visitors. The first visit after that takes about a minute.
- Saved answers made online and the daily call counter reset when it restarts. The committed results do not.
- 750 free hours a month, which covers one service running all month.

Share the address and the password with Anna separately.

## 9. Using the demo

| Tab | Use it to |
|---|---|
| Results | See the recommendation, the scorecard, latency per question, results by category, calibration, and what each model got wrong |
| Try a message | Send any message, or one of the examples, to every model and compare their decisions side by side. Earlier turns can be added for follow-ups |
| Test set | Browse the 80 labelled questions, filter by category or by wrong answers, open one to compare each model with the expected answer, and run it live |
| Helpers | Try the price reader and product matcher on their own |
| How it works | A short explanation of the setup and the decision rule |

The **Thresholds** button in the top bar changes how probabilities become decisions. Results and decisions update at once, without any model calls. To keep new values, copy them into `config/settings.yaml` and run `dmb report`.

## 10. If something goes wrong

| Problem | Fix |
|---|---|
| `dmb check` says missing | The named variable is empty in `.env` |
| A setup returns an error in `dmb ask` | Run it with `--json` and send me the output |
| The web page says the UI is not built | Run `npm ci && npm run build` in `web/` |
| Logged out after every restart | Set `SESSION_SECRET` |
| "Daily limit used up" online | Raise `LIVE_CALLS_PER_DAY` in Render, or wait for the next UTC day |
| Render build fails | Open the deploy log in Render and send me the last lines |
