# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Command line interface."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from .core import audit, has_blockers, parse_csv, render_csv, render_text


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="commission-clawback-guard",
        description="Audit plot/flat sales commission against collection triggers and cancellation clawback.")
    parser.add_argument("input", help="bookings CSV path, or - for stdin")
    parser.add_argument("--today", help="audit date YYYY-MM-DD (default: today)")
    parser.add_argument("--clawback", choices=["full", "pro-rata", "none"], default="full",
                        help="default cancellation policy when a row has none (default: full)")
    parser.add_argument("--release-sla-days", type=int, default=30,
                        help="flag payable commission on bookings older than this (default: 30)")
    parser.add_argument("--lang", choices=["en", "bn"], default="en")
    parser.add_argument("--format", choices=["text", "json", "csv"], default="text")
    parser.add_argument("--strict", action="store_true",
                        help="exit 2 when clawback/overpayment/double-booking is found")
    args = parser.parse_args(argv)

    if args.input == "-":
        text = sys.stdin.read()
    else:
        with open(args.input, encoding="utf-8-sig") as handle:
            text = handle.read()
    report = audit(parse_csv(text),
                   today=date.fromisoformat(args.today) if args.today else None,
                   clawback=args.clawback, release_sla_days=args.release_sla_days)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.format == "csv":
        print(render_csv(report), end="")
    else:
        print(render_text(report, args.lang), end="")
    return 2 if args.strict and has_blockers(report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
