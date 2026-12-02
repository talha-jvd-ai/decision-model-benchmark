"""Run the test set through the setups, save predictions, and score them.

Results go to data/results/latest.json (merged across runs, so one setup can be
rerun on its own) with a timestamped copy in data/results/runs/.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from .config import RESULTS_DIR, Settings, Thresholds, get_settings
from .engine import Engine
from .helpers.products import Catalog, get_catalog
from .metrics import ItemScore, Recommendation, SetupSummary, Verdict, apply_decision_rule, judge, recommend, summarise
from .schema import RawPrediction, TestItem

LATEST_FILE = RESULTS_DIR / "latest.json"


class PredictionRecord(BaseModel):
    setup_id: str
    item_id: str
    raw: RawPrediction
    raw_reversed: RawPrediction | None = None


class RunFile(BaseModel):
    run_id: str
    created_at: str
    testset_hash: str
    testset_size: int
    setups: dict[str, dict] = Field(default_factory=dict)
    predictions: list[PredictionRecord] = Field(default_factory=list)


def testset_hash(items: list[TestItem]) -> str:
    blob = json.dumps([item.model_dump(mode="json") for item in items], sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def load_run(path: Path = LATEST_FILE) -> RunFile | None:
    if not path.is_file():
        return None
    return RunFile.model_validate_json(path.read_text(encoding="utf-8"))


def save_run(run: RunFile, path: Path = LATEST_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = run.model_dump_json(exclude_none=False)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    archive = path.parent / "runs" / f"{run.run_id}.json"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(text, encoding="utf-8")


async def run_evaluation(
    engine: Engine,
    items: list[TestItem],
    setup_ids: list[str],
    *,
    use_cache: bool = True,
    stability: bool = True,
    progress: Callable[[str, int, int], None] | None = None,
) -> list[PredictionRecord]:
    settings = engine.settings

    async def one(setup_id: str, item: TestItem, counter: dict[str, int]) -> PredictionRecord:
        raw = await engine.predict(setup_id, item.history, item.message, use_cache=use_cache)
        raw_rev = None
        if stability and settings.setups[setup_id].kind == "decision" and raw.error is None:
            raw_rev = await engine.predict(setup_id, item.history, item.message, reverse_options=True, use_cache=use_cache)
        counter[setup_id] += 1
        if progress:
            progress(setup_id, counter[setup_id], len(items))
        return PredictionRecord(setup_id=setup_id, item_id=item.id, raw=raw, raw_reversed=raw_rev)

    counter = {sid: 0 for sid in setup_ids}
    tasks = [one(sid, item, counter) for sid in setup_ids for item in items]
    return list(await asyncio.gather(*tasks))


def merge_run(
    previous: RunFile | None, records: list[PredictionRecord], items: list[TestItem], settings: Settings
) -> RunFile:
    now = datetime.now(timezone.utc)
    run = RunFile(
        run_id=now.strftime("%Y%m%dT%H%M%SZ"),
        created_at=now.isoformat(),
        testset_hash=testset_hash(items),
        testset_size=len(items),
    )
    # Replace only the (setup, question) pairs that were rerun, so a quick
    # --limit run does not wipe the full results of that setup.
    new_keys = {(r.setup_id, r.item_id) for r in records}
    new_setups = {r.setup_id for r in records}
    if previous and previous.testset_hash == run.testset_hash:
        run.predictions = [p for p in previous.predictions if (p.setup_id, p.item_id) not in new_keys]
        run.setups = dict(previous.setups)
    run.predictions += records
    for sid in new_setups:
        s = settings.setups[sid]
        run.setups[sid] = {"label": s.label, "kind": s.kind, "model": s.model, "provider": s.provider, "ran_at": now.isoformat()}
    return run


class Scored(BaseModel):
    summaries: dict[str, SetupSummary]
    verdicts: list[Verdict]
    recommendation: Recommendation
    items: list[ItemScore]


def score_run(
    run: RunFile,
    items: list[TestItem],
    thresholds: Thresholds | None = None,
    settings: Settings | None = None,
    catalog: Catalog | None = None,
) -> Scored:
    settings = settings or get_settings()
    catalog = catalog if catalog is not None else get_catalog()
    t = thresholds or settings.thresholds
    by_id = {item.id: item for item in items}
    per_setup: dict[str, list[ItemScore]] = {}
    versions: dict[str, set[str]] = {}
    for record in run.predictions:
        item = by_id.get(record.item_id)
        if item is None or record.setup_id not in settings.setups:
            continue
        per_setup.setdefault(record.setup_id, []).append(judge(item, record.raw, t, record.raw_reversed, catalog))
        for call in record.raw.calls:
            if call.purpose == "decide" and call.model_version:
                versions.setdefault(record.setup_id, set()).add(call.model_version)

    order = [sid for sid in settings.setups if sid in per_setup]
    summaries = {
        sid: summarise(sid, settings, per_setup[sid], by_id, sorted(versions.get(sid, set()))) for sid in order
    }
    verdicts = apply_decision_rule(summaries)
    all_items = [score for sid in order for score in per_setup[sid]]
    return Scored(summaries=summaries, verdicts=verdicts, recommendation=recommend(summaries, verdicts), items=all_items)
