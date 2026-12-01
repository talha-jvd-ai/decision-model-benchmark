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
| 2. Labelled test set | Next |
| 3. Four model adapters | Planned |
| 4. Evaluation runner and report | Planned |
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

## Project layout

```
config/settings.yaml      models, prices, thresholds
src/dmb/schema.py         shared types: test items, predictions, decisions
src/dmb/decide.py         probabilities to final decision, with the confidence gate
src/dmb/helpers/price.py  reads price limits from a message
src/dmb/helpers/products.py  catalog index and product name matching
src/dmb/cache.py          file cache for model responses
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
