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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
