"""Command line entry point: dmb <command>."""

from __future__ import annotations

import argparse
import json
import sys

from .config import CATALOG_INDEX, SETTINGS_FILE, TESTSET_FILE, get_secrets, get_settings, missing_keys


def cmd_check(_: argparse.Namespace) -> int:
    settings = get_settings()
    secrets = get_secrets()
    print(f"Settings: {SETTINGS_FILE}")
    print("Setups:")
    ready = 0
    for setup in settings.setups.values():
        missing = missing_keys(setup, secrets)
        status = "ready" if not missing else "missing " + ", ".join(missing)
        ready += not missing
        print(f"  {setup.id:<18} {setup.label:<28} model={setup.model:<12} {status}")
    print(f"Catalog index: {'found' if CATALOG_INDEX.is_file() else 'not built yet'} ({CATALOG_INDEX})")
    print(f"Test set: {'found' if TESTSET_FILE.is_file() else 'not built yet'} ({TESTSET_FILE})")
    print(f"{ready} of {len(settings.setups)} setups have their keys.")
    return 0


def cmd_price(args: argparse.Namespace) -> int:
    from .helpers.price import parse_price_range

    print(parse_price_range(args.text).model_dump_json())
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    from .helpers.products import get_catalog

    settings = get_settings()
    catalog = get_catalog()
    if not len(catalog):
        print("Catalog index not built yet. See README.")
        return 1
    result = catalog.match(args.text, settings.product_match.min_score, settings.product_match.min_margin)
    print(json.dumps(result.model_dump(), indent=2))
    return 0


def _parse_history(items: list[str]) -> list:
    from .schema import Turn

    turns = []
    for item in items or []:
        role, _, text = item.partition(":")
        role = role.strip().lower()
        if role not in ("user", "assistant") or not text.strip():
            raise SystemExit(f"History items look like 'user: text' or 'assistant: text', got: {item!r}")
        turns.append(Turn(role=role, text=text.strip()))
    return turns


def cmd_ask(args: argparse.Namespace) -> int:
    import asyncio

    from .decide import decide
    from .engine import Engine

    settings = get_settings()
    setup_ids = [s.strip() for s in args.setups.split(",")] if args.setups else list(settings.setups)
    unknown = [s for s in setup_ids if s not in settings.setups]
    if unknown:
        raise SystemExit(f"Unknown setups: {', '.join(unknown)}. Choose from {', '.join(settings.setups)}")
    history = _parse_history(args.history)

    async def run():
        async with Engine() as engine:
            return await asyncio.gather(
                *(engine.predict(s, history, args.message, use_cache=not args.fresh) for s in setup_ids)
            )

    results = asyncio.run(run())
    for raw in results:
        label = settings.setups[raw.setup_id].label
        print(f"\n== {label} ==")
        if raw.error:
            print(f"error: {raw.error}")
            continue
        final = decide(raw, settings.thresholds)
        cached = all(c.from_cache for c in raw.calls)
        print(f"action={final.action} route={final.route} confidence={final.route_confidence:.2f}{' (gated)' if final.gated else ''}")
        print(
            f"attack={raw.flag_probs.get('attack', 0):.2f} emergency={raw.flag_probs.get('emergency', 0):.2f} "
            f"caution={raw.flag_probs.get('caution', 0):.2f} follow_up={raw.flag_probs.get('follow_up', 0):.2f} "
            f"ingredient_info={raw.flag_probs.get('needs_ingredient_info', 0):.2f}"
        )
        print(
            f"form={final.form} tags={final.tags} sort={final.sort_by} "
            f"price=[{final.min_price}, {final.max_price}] product={final.product_id}"
        )
        if raw.extracted.standalone_question and raw.extracted.standalone_question != args.message:
            print(f"standalone: {raw.extracted.standalone_question}")
        print(f"latency={raw.latency_ms:.0f} ms cost=${raw.cost_usd:.6f} calls={len(raw.calls)}{' from cache' if cached else ''}")
        if args.json:
            print(raw.model_dump_json(indent=2))
    return 0


def cmd_build_catalog(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .catalog_build import build, find_raw_file, write

    raw = Path(args.path) if args.path else find_raw_file()
    products, tags, report = build(raw)
    write(products, tags)
    print(f"Read {raw}")
    print(f"Wrote {len(products)} products to {CATALOG_INDEX}")
    print(f"Tags used as router questions ({len(tags)}): {', '.join(f'{t.label} ({t.count})' for t in tags)}")
    if report["tags_dropped"]:
        print(f"Tags left out (too rare): {report['tags_dropped']}")
    print(f"Forms: {report['forms']}")
    if report["forms_mapped_to_other"]:
        print(f"Forms mapped to other: {report['forms_mapped_to_other']}")
    return 0


def cmd_validate(_: argparse.Namespace) -> int:
    from .helpers.products import get_catalog
    from .testset import category_counts, helper_warnings, load_testset, validate_testset
    from .vocab import get_vocab

    items = load_testset()
    if not items:
        print(f"No test set found at {TESTSET_FILE}")
        return 1
    problems = validate_testset(items, get_catalog(), get_vocab())
    print(f"{len(items)} questions: {category_counts(items)}")
    for problem in problems:
        print(f"  problem: {problem}")
    for warning in helper_warnings(items, get_catalog()):
        print(f"  helper note: {warning}")
    print("Test set is valid." if not problems else f"{len(problems)} problems found.")
    return 0 if not problems else 1


def cmd_eval(args: argparse.Namespace) -> int:
    import asyncio

    from .engine import Engine
    from .evaluation import load_run, merge_run, run_evaluation, save_run, score_run
    from .report import write_report
    from .testset import load_testset

    settings = get_settings()
    items = load_testset()
    if not items:
        print(f"No test set found at {TESTSET_FILE}")
        return 1
    if args.category:
        items = [i for i in items if i.category == args.category]
    if args.limit:
        items = items[: args.limit]
    setup_ids = [s.strip() for s in args.setups.split(",")] if args.setups else list(settings.setups)
    unknown = [s for s in setup_ids if s not in settings.setups]
    if unknown:
        raise SystemExit(f"Unknown setups: {', '.join(unknown)}")

    async def run():
        last_printed: dict[str, int] = {}

        def progress(setup_id: str, done: int, total: int) -> None:
            step = max(1, total // 10)
            if done == total or done - last_printed.get(setup_id, 0) >= step:
                last_printed[setup_id] = done
                print(f"  {setup_id:<18} {done}/{total}", flush=True)

        async with Engine() as engine:
            status = engine.setup_status()
            ready = [s for s in setup_ids if not status[s]]
            for s in setup_ids:
                if status[s]:
                    print(f"Skipping {s}: missing {', '.join(status[s])}")
            if not ready:
                return []
            print(f"Running {len(items)} questions on {', '.join(ready)}"
                  f"{' (cache off)' if args.fresh else ''}{'' if args.no_stability else ' with the stability check'}")
            return await run_evaluation(
                engine, items, ready, use_cache=not args.fresh, stability=not args.no_stability, progress=progress
            )

    records = asyncio.run(run())
    if not records:
        print("Nothing was run.")
        return 1
    all_items = load_testset()
    run_file = merge_run(load_run(), records, all_items, settings)
    save_run(run_file)
    scored = score_run(run_file, all_items, settings=settings)
    paths = write_report(run_file, scored, all_items)
    _print_summary(scored)
    print(f"\nReport: {paths['report']}")
    return 0


def cmd_report(_: argparse.Namespace) -> int:
    from .evaluation import load_run, score_run
    from .report import write_report
    from .testset import load_testset

    run_file = load_run()
    if run_file is None:
        print("No results yet. Run: dmb eval")
        return 1
    items = load_testset()
    scored = score_run(run_file, items)
    paths = write_report(run_file, scored, items)
    _print_summary(scored)
    print(f"\nReport: {paths['report']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import os

    import uvicorn

    port = args.port or int(os.environ.get("PORT", "8000"))
    host = args.host or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    if not get_secrets().app_password:
        print("Warning: APP_PASSWORD is not set, so nobody can log in. Add it to .env.")
    print(f"Open http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}")
    uvicorn.run(
        "dmb.web.app:get_app",
        factory=True,
        host=host,
        port=port,
        reload=args.reload,
        proxy_headers=True,
        # The hosting proxy terminates HTTPS in front of the container
        forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "*"),
    )
    return 0


def _print_summary(scored) -> None:
    print("\nSetup                         Route   Filter  Safety  All     p50 ms  p95 ms  $/1k")
    for s in scored.summaries.values():
        def f(v, w=7):
            return (f"{v}" if v is not None else "n/a").ljust(w)

        print(
            f"{s.label[:29]:<30}{f(s.route_accuracy)} {f(s.filter_accuracy)} {f(s.safety_recall)} "
            f"{f(s.all_correct)} {f(s.latency_p50_ms)} {f(s.latency_p95_ms)} {f(s.cost_per_1000_usd)}"
        )
    rec = scored.recommendation
    print(f"\nRecommendation: {rec.title}")
    for reason in rec.reasons:
        print(f"  - {reason}")
    for other in rec.others:
        print(f"  * {other}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dmb", description="Decision model benchmark")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Show setups, missing keys and data files").set_defaults(func=cmd_check)

    p = sub.add_parser("price", help="Read a price range from text")
    p.add_argument("text")
    p.set_defaults(func=cmd_price)

    p = sub.add_parser("match", help="Match a product name against the catalog")
    p.add_argument("text")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("ask", help="Send one message to one or more setups and print their decisions")
    p.add_argument("message")
    p.add_argument("--setups", help="Comma separated setup ids. Default: all setups")
    p.add_argument("--history", nargs="*", help="Earlier turns, each as 'user: text' or 'assistant: text'")
    p.add_argument("--fresh", action="store_true", help="Skip the cache and call the models again")
    p.add_argument("--json", action="store_true", help="Also print the full raw prediction")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("build-catalog", help="Build the catalog index and tag list from the raw export")
    p.add_argument("path", nargs="?", help="Raw catalog JSON. Default: the file in data/catalog/raw/")
    p.set_defaults(func=cmd_build_catalog)

    sub.add_parser("validate", help="Check the test set labels").set_defaults(func=cmd_validate)

    p = sub.add_parser("eval", help="Run the test set and write the report")
    p.add_argument("--setups", help="Comma separated setup ids. Default: all setups with keys")
    p.add_argument("--fresh", action="store_true", help="Skip the cache and call the models again")
    p.add_argument("--no-stability", action="store_true", help="Skip the reordered options run")
    p.add_argument("--limit", type=int, help="Only the first N questions (quick smoke test)")
    p.add_argument("--category", help="Only one category")
    p.set_defaults(func=cmd_eval)

    sub.add_parser("report", help="Rescore saved results with the current thresholds").set_defaults(func=cmd_report)

    p = sub.add_parser("serve", help="Start the web demo")
    p.add_argument("--host", help="Default 127.0.0.1, or 0.0.0.0 when PORT is set")
    p.add_argument("--port", type=int, help="Default: PORT or 8000")
    p.add_argument("--reload", action="store_true", help="Restart on code changes (development)")
    p.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
