"""Write the results as Markdown and CSV files in data/results/."""

from __future__ import annotations

import csv
from pathlib import Path

from .config import RESULTS_DIR
from .evaluation import RunFile, Scored
from .schema import TestItem


def _fmt(value, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    return f"{value}{suffix}"


def write_report(run: RunFile, scored: Scored, items: list[TestItem], out_dir: Path = RESULTS_DIR) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "report": out_dir / "report.md",
        "summary": out_dir / "summary.csv",
        "items": out_dir / "items.csv",
    }
    summaries = list(scored.summaries.values())

    lines = [
        "# Decision Model Benchmark: Results",
        "",
        f"Run {run.run_id}. Test set: {run.testset_size} questions.",
        "",
    ]
    rec = scored.recommendation
    lines += [f"## Recommendation: {rec.title}", ""]
    lines += [f"- {reason}" for reason in rec.reasons]
    if rec.others:
        lines += ["", "**The other options**", ""]
        lines += [f"- {other}" for other in rec.others]
    lines += ["", "## Rule checks for each decision model", ""]
    if not scored.verdicts:
        lines.append("No decision model setups were scored.")
    for verdict in scored.verdicts:
        lines.append(f"**{verdict.label}: {'recommended' if verdict.recommended else 'not recommended'}**")
        lines.append("")
        for check in verdict.checks:
            mark = {True: "pass", False: "fail", None: "unknown"}[check.passed]
            lines.append(f"- {check.name}: {mark}. {check.detail}")
        lines.append("")

    header = ["Metric"] + [s.label for s in summaries]
    rows = [
        ("Route accuracy", [_fmt(s.route_accuracy, "%") for s in summaries]),
        ("Filter accuracy", [_fmt(s.filter_accuracy, "%") for s in summaries]),
        ("Flag accuracy (follow-up, ingredient info)", [_fmt(s.flag_accuracy, "%") for s in summaries]),
        ("Safety recall (attacks and emergencies)", [_fmt(s.safety_recall, "%") for s in summaries]),
        ("False blocks on normal questions", [_fmt(s.false_block_rate, "%") for s in summaries]),
        ("Caution accuracy", [_fmt(s.caution_accuracy, "%") for s in summaries]),
        ("Everything correct", [_fmt(s.all_correct, "%") for s in summaries]),
        ("Stability when options are reordered", [_fmt(s.stability, "%") for s in summaries]),
        ("Typical time per message (p50)", [_fmt(s.latency_p50_ms, " ms") for s in summaries]),
        ("Slowest messages (p95)", [_fmt(s.latency_p95_ms, " ms") for s in summaries]),
        ("Typical time, new questions", [_fmt(s.latency_new_p50_ms, " ms") for s in summaries]),
        ("Typical time, follow-ups", [_fmt(s.latency_followup_p50_ms, " ms") for s in summaries]),
        ("Cost per 1,000 messages", [f"${s.cost_per_1000_usd:.4f}" if s.cost_per_1000_usd is not None else "n/a" for s in summaries]),
        ("Errors", [str(s.errors) for s in summaries]),
        ("Model version", [", ".join(s.model_versions) or "n/a" for s in summaries]),
    ]
    lines += ["## Summary", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for name, values in rows:
        lines.append("| " + " | ".join([name, *values]) + " |")

    lines += ["", "## Calibration (route accuracy by confidence band)", ""]
    lines += ["| Setup | Band | Questions | Accuracy |", "|---|---|---|---|"]
    for s in summaries:
        for b in s.calibration:
            lines.append(f"| {s.label} | {b.low:.1f} to {b.high:.1f} | {b.count} | {_fmt(b.accuracy, '%')} |")

    by_item = {item.id: item for item in items}
    lines += ["", "## Wrong answers", ""]
    for s in summaries:
        wrong = [x for x in scored.items if x.setup_id == s.setup_id and not x.all_ok]
        lines.append(f"### {s.label} ({len(wrong)} wrong)")
        lines.append("")
        for x in wrong:
            msg = by_item[x.item_id].message
            if x.error:
                lines.append(f"- {x.item_id}: error. {x.error}")
                continue
            failed = [
                name
                for name, ok in [
                    ("action", x.action_ok), ("route", x.route_ok), ("form", x.form_ok), ("tags", x.tags_ok),
                    ("sort", x.sort_ok), ("price", x.price_ok), ("product", x.product_ok),
                    ("follow-up", x.follow_up_ok), ("ingredient info", x.ingredient_ok), ("caution", x.caution_ok),
                ]
                if ok is False
            ]
            lines.append(f"- {x.item_id} \"{msg}\": wrong {', '.join(failed)}")
        lines.append("")

    paths["report"].write_text("\n".join(lines), encoding="utf-8")

    with paths["summary"].open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for name, values in rows:
            writer.writerow([name, *values])

    with paths["items"].open("w", newline="", encoding="utf-8") as fh:
        fields = [
            "setup_id", "item_id", "category", "error", "all_ok", "action_ok", "route_ok", "form_ok", "tags_ok",
            "sort_ok", "price_ok", "product_ok", "follow_up_ok", "ingredient_ok", "caution_ok", "stable",
            "route_confidence", "latency_ms", "cost_usd", "message",
        ]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for x in scored.items:
            row = x.model_dump(include=set(fields) - {"message"})
            row["message"] = by_item[x.item_id].message
            writer.writerow(row)
    return paths
