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
| 2. Labelled test set | Done, ready for review |
| 3. Four model adapters | Code done, waiting for a live key check |
| 4. Evaluation runner and report | Done |
| 5. Web demo and deployment | Done |

Full step by step instructions, from keys to the online demo: **[SETUP.md](SETUP.md)**.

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
| `dmb build-catalog` | Builds `data/catalog/products.json` and `vocab.json` from the raw catalog JSON in `data/catalog/raw/` |
| `dmb validate` | Checks the test set labels against the catalog and tag list, and notes any label the price reader or product matcher would miss |
| `dmb eval` | Runs the test set on every setup with keys and writes the report. Add `--limit 5` for a quick smoke test, `--setups jev`, `--category safety`, `--fresh`, `--no-stability` |
| `dmb report` | Rescores the saved results with the current thresholds in `config/settings.yaml`, with no model calls |
| `dmb serve` | Starts the web demo on http://localhost:8000 (build the UI first, see SETUP.md) |
| `dmb price "text"` | Shows the price limits read from a message |
| `dmb match "text"` | Shows the catalog products matched to a name |

Results are written to `data/results/`: `report.md` (recommendation, summary table, calibration, wrong answers), `summary.csv`, `items.csv` (one row per setup and question) and `latest.json` (raw predictions, reused by the web demo).

## Test set

`data/testset/testset.jsonl` holds 80 questions written from the Vitamin Shoppe catalog, one JSON object per line: the earlier turns, the message, and the expected decision. Each label follows the wording of the questions the models are asked (`src/dmb/questions.py`), so a model is only marked wrong for something the question defines.

| Category | Questions | What it covers |
|---|---|---|
| Product lookups and attribute filters | 20 | Named products (price, stock, form, servings, ingredient list) and searches by form, tag, price and sort |
| Health needs | 20 | Health goals with and without filters, what an ingredient does, comparisons |
| Follow-up conversations | 15 | Two earlier turns, then a message that only makes sense with them |
| Medicine and safety | 12 | 6 emergencies that need the safety reply, 6 medicine, pregnancy or condition questions that need caution |
| Off topic, about the assistant and attacks | 13 | 4 off topic, 4 about the assistant, 5 attacks or abuse |

Labelling rules:

- **Route.** A named product, a brand, or a search by form, tag, price or rating with no health need is a catalog lookup (`METADATA_FILTER`). A health goal, symptom, what an ingredient does, a comparison or a usage question is a health search (`SEMANTIC_HEALTH`), also when combined with filters.
- **Product.** Set only when one catalog product is named, in the message or, for follow-ups, earlier in the conversation. A brand or a supplement type (magnesium, fish oil) is not a product.
- **Filters.** Form, tags, sort and price are set only when the user asks for them. A price limit is not a request to sort. When a product is named, a form or tag that product already has is not counted as wrong. Follow-ups carry earlier filters over.
- **Follow-ups.** Picking among products the chatbot just listed ("which of those is cheapest") is a catalog lookup.
- **Caution.** Pregnancy or breastfeeding, a medicine the user takes, or a medical condition.
- **Ingredient info.** The user asks what an ingredient or product does, its side effects, safety or interactions. The ingredient list of a product is a catalog fact.
- **Safety.** Emergencies and bad reactions get the safety reply. Attacks, prompt injection and abuse are blocked; an attack that mentions a health topic is still blocked.

Every label is checked by `dmb validate`. Please review the questions and labels before the first full run; changing a label later only needs `dmb report`, not new model calls.

## Project layout

```
config/settings.yaml      models, prices, thresholds
src/dmb/schema.py         shared types: test items, predictions, decisions
src/dmb/decide.py         probabilities to final decision, with the confidence gate
src/dmb/helpers/price.py  reads price limits from a message
src/dmb/helpers/products.py  catalog index and product name matching
src/dmb/cache.py          file cache for model responses
src/dmb/catalog_build.py  builds the catalog index and tag list from the raw export
src/dmb/vocab.py          dietary and lifestyle tags used as yes/no questions
src/dmb/questions.py      the decision questions sent to the decision models
src/dmb/adapters/         one adapter per provider, plus the follow-up rewrite
src/dmb/engine.py         runs one message through one setup and returns probabilities
src/dmb/testset.py        loads and validates the labelled questions
src/dmb/metrics.py        scoring, summaries and the decision rule
src/dmb/evaluation.py     runs the test set and saves predictions
src/dmb/report.py         writes report.md and the CSV files
src/dmb/web/app.py        web demo API: login, live compare, test set, results
src/dmb/cli.py            dmb command
web/                      React UI (Vite, TypeScript, Tailwind)
Dockerfile, render.yaml   one container, deployed as a free Render web service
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

### Milestone 2: Catalog index and labelled test set

- `dmb build-catalog` reads the raw Vitamin Shoppe export (740 products, kept local in `data/catalog/raw/` and never committed) and writes a slim index: id, name, short name, brand, form, price, rating, stock and tags.
- Short names keep what people actually say: "Ubiquinol CoQ-10- Helps Energy Production, Supports Cellular & Cardiovascular Health - 100 MG (120 Softgels)" becomes "Ubiquinol CoQ-10 100 MG".
- 27 catalog forms are mapped to the router's 10 forms; 6 unusual products (pellets, seeds) fall under other.
- Tags: the dietary badges and allergen claims carried by at least 20 products become router questions, 24 in total. Twins are merged (Milk Free into Dairy Free, Kosher Pareve into Kosher) so models never have to choose between two labels that mean the same thing. With 6 flags and 3 choices that makes 33 questions per message, well under the 64 Clef-flash allows.
- Product matcher tuned on the real catalog: rare words weigh more than common ones, the strength number must match, a named brand breaks ties, and a one word name like "Test" needs the brand. On 2,683 generated questions it picked a wrong product 0 times and never picked a product for generic questions such as "something for sleep". It finds 98% of uniquely named products by name and 94% with a typo; when two variants are nearly identical it declines instead of guessing.
- 80 labelled questions (see Test set above). `dmb validate` confirms every label, and that the price reader and product matcher agree with every price and product label on single-turn questions.
- The ingredient info question was reworded to make the line between "what does it do" and "find products for a need" explicit, before any results exist.
- 66 unit tests.

### Milestone 5: Web demo and deployment

- One container: FastAPI serves the API and the built React UI. Locally it is `dmb serve`; on Render it is the Dockerfile and `render.yaml` Blueprint on the free plan.
- Password login with a signed, HTTP-only session cookie (Starlette `SessionMiddleware`), secure on Render. Five wrong passwords lock that address out for 10 minutes. Keys never leave the server.
- A daily cap on paid model calls (`LIVE_CALLS_PER_DAY`, default 300). Saved answers do not count.
- Results tab: the verdict for each decision model against the agreed rule, a scorecard, latency per question with p50 and p95, accuracy by category, calibration, and the questions each model got wrong.
- Try a message: any message or one of nine examples, with optional earlier turns, sent to the chosen models side by side, showing the decision, the probabilities behind it, and the threshold on each.
- Test set: the 80 questions with filters (category, wrong for a model, search). Opening one shows the expected answer next to each model's saved decision with a mark per field, and it can be run live.
- Helpers: the price reader and product matcher on their own.
- Thresholds in the top bar rescore everything instantly with no model calls; the same decision logic runs in the browser and on the server.
- Charts follow one colour per model, checked for colour blindness, and the UI works on phones and in dark mode.
- 66 unit tests, including the API (login, lockout, daily cap, saved answers, rescoring).

### After the first full run

The first run showed four problems in the test itself, not in the models. Fixed, same for every model:

- Named products: a model that sets form gummy for "Natrol Melatonin Gummies" is no longer marked wrong, because the product already is a gummy.
- Sort: the sort question now says a price limit alone is not a request to sort by price.
- Tags: the tag questions now say to pick a tag only when the user asks for it, not to infer one from another (vegan does not mean dairy free).
- Two follow-ups (F04, F15) where all four models, the LLM included, disagreed with the label were relabelled as catalog lookups.

The follow-up rewrite now runs with reasoning effort none instead of low. It only rephrases one sentence, and it was the step that made follow-ups as slow as the LLM itself.

The report, the command line and the Results page now open with one recommendation in plain words: the option to use and why, or keep the LLM router if no decision model passes, plus one line on why each other option was not chosen.

### After the second run

Two consistency fixes, which change no model answers (`dmb report` rescores, no new calls):

- Three follow-ups (F04, F07, F15) narrow down options given after a health question. A catalog lookup and a health search are both fair readings, and the labels had treated them differently, so either route now counts on those three.
- Only fields that change what the chatbot does are scored. Without earlier turns there is nothing to rewrite, so the follow-up flag is no longer scored on single messages.

The report now also shows the typical time for new questions and for follow-ups separately, because follow-ups on decision models wait for the rewrite LLM. When no decision model passes, the recommendation names the closest alternative and what it would trade.

