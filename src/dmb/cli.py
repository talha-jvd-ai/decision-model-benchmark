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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
