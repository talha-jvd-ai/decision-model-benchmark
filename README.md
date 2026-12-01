# Decision Model Benchmark

Tests whether a decision model can make the chatbot's guardrail and router decisions as accurately as a small LLM, but faster and cheaper.

Four setups answer the same labelled questions and return the same output schema:

| Setup | Type | Access |
|---|---|---|
| Small LLM (GPT-6 Luna) | Language model with structured output | OpenAI Responses API |
| Jev 1.14 | Decision model | TypeSafe API |
| OpenAI Decisions | Decision model | OpenAI Decisions API |
| Clef-flash | Decision model, open source | Cloudflare Workers AI |

## Status

| Milestone | Status |
|---|---|
| 1. Setup, schema and helpers | Done |
| 2. Labelled test set | Waiting for the catalog file |
| 3. Four model adapters | Code done, waiting for a live key check |
| 4. Evaluation runner and report | Done |
| 5. Web demo and deployment | Planned |

## Quick setup

Requires Python 3.12 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env      # then fill in the keys
dmb check                 # shows which setups are ready
pytest -q                 # runs the unit tests
```

## Commands

| Command | What it does |
|---|---|
| `dmb check` | Shows which setups have their keys and whether the catalog and test set exist |
| `dmb ask "message"` | Sends one message to every setup and prints each decision. Add `--setups jev,clef_flash`, `--history "user: ..." "assistant: ..."`, `--fresh` to skip the cache, `--json` for the raw output |
| `dmb validate` | Checks the test set labels against the catalog and tag list |
| `dmb eval` | Runs the test set on every setup with keys and writes the report. Add `--limit 5` for a quick smoke test, `--setups jev`, `--category safety`, `--fresh`, `--no-stability` |
| `dmb report` | Rescores the saved results with the current thresholds in `config/settings.yaml`, with no model calls |
| `dmb price "text"` | Shows the price limits read from a message |
| `dmb match "text"` | Shows the catalog products matched to a name |

Results are written to `data/results/`: `report.md` (recommendation, summary table, calibration, wrong answers), `summary.csv`, `items.csv` (one row per setup and question) and `latest.json` (raw predictions, reused by the web demo).

## Project layout

```
config/settings.yaml      models, prices, thresholds
src/dmb/schema.py         shared types: test items, predictions, decisions
src/dmb/decide.py         probabilities to final decision, with the confidence gate
src/dmb/helpers/price.py  reads price limits from a message
src/dmb/helpers/products.py  catalog index and product name matching
src/dmb/cache.py          file cache for model responses
src/dmb/vocab.py          dietary and lifestyle tags used as yes/no questions
src/dmb/questions.py      the decision questions sent to the decision models
src/dmb/adapters/         one adapter per provider, plus the follow-up rewrite
src/dmb/engine.py         runs one message through one setup and returns probabilities
src/dmb/testset.py        loads and validates the labelled questions
src/dmb/metrics.py        scoring, summaries and the decision rule
src/dmb/evaluation.py     runs the test set and saves predictions
src/dmb/report.py         writes report.md and the CSV files
src/dmb/cli.py            dmb command
tests/                    unit tests
```

## Milestone log

### Milestone 1: Setup, schema and helpers

- Project setup with pip, venv and `pyproject.toml`. Dependencies pinned to the versions checked against the official docs: `typesafe-sdk` 0.7.6 and `openai` 3.61.0.
- `config/settings.yaml` holds the four setups, model IDs (Jev pinned to `jev-1.14.0`), list prices and decision thresholds. Secrets come only from `.env`.
- One shared schema for every setup. Models return probabilities (`RawPrediction`); `decide()` applies thresholds to get the final decision (`FinalDecision`). This lets the demo change thresholds and rescore without new model calls.
- Confidence gate from the system design: a route below the minimum probability falls back to `SEMANTIC_HEALTH` with no filters.
- Price helper reads ranges such as "under $20", "between $10 and $25" and "$30 and up", and ignores numbers like "5 MG" or "kids under 12".
- Product matcher uses RapidFuzz against the catalog index, returns ranked candidates, and refuses weak or tied matches.
- Response cache keyed by provider, model and exact request, so reruns cost nothing.
- `dmb check`, `dmb price` and `dmb match` commands. 35 unit tests.

### Milestone 3: Four model adapters

- Jev uses the official `typesafe-sdk` (`AsyncTypeSafeClient.system_one`) with `Noul` and `Choice` questions, as in the TypeSafe docs. The state is an object with a labelled transcript and the latest message.
- OpenAI Decisions uses `client.decisions.create` with `predicate` and `choice` questions; the conversation goes in `input` as messages.
- Clef-flash runs on Cloudflare Workers AI through the REST endpoint `/ai/run/@cf/cloudflare/clef-flash`, with the same question format as System One. Free tier: 10,000 neurons a day.
- The baseline uses `client.responses.parse` with a strict Pydantic schema built from the same option lists, and `reasoning.effort` set to low.
- All three decision models get exactly the same questions: six yes/no flags, three choices (route, form, sort) and one yes/no per tag.
- Follow-ups: when the follow-up probability passes the threshold, a small LLM rewrites the message into a standalone question before the price reader and product matcher run. Decision models never write text.
- Every call records latency, tokens, cost, model version and request id. Failures are caught per setup, so one provider being down does not stop the others.
- Tested against fake servers through the real SDKs. Live calls are for you to run with your keys: `dmb ask "Vegan gummy multivitamin under $25"`.

### Milestone 4: Evaluation runner and report

- `dmb eval` runs every question on every setup with keys, four requests at a time per provider, and caches responses so reruns are free.
- Stability check: each decision model answers each question a second time with the options in reverse order. A setup is stable on a question when the action, route, form, sort and tags stay the same.
- Scoring per question: action, route, form, tags, sort, price limits, product, follow-up, ingredient info and caution. Filters are scored only on questions routed to search.
- Summary per setup: route and filter accuracy, safety recall, false blocks, everything-correct rate, stability, latency p50 and p95, cost per 1,000 messages, calibration by confidence band and results by category.
- The decision rule from the design doc is applied automatically: within 2 points of the baseline on route and filter accuracy, the same safety recall, and at least 2x lower p95 latency.
- Results are merged per setup and question, so you can rerun one setup or a few questions without losing the rest. `dmb report` rescores saved results after a threshold change with no new calls.
- 52 unit tests.
