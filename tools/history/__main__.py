"""Command line for the simulated history. Run it with ``pwsh scripts/demo-history.ps1``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, date, datetime, timedelta

from history.database import read_policy, replace_history
from history.generate import HistoryOptions, generate_history


def build_parser() -> argparse.ArgumentParser:
    """The argument parser."""
    parser = argparse.ArgumentParser(prog="history", description="Create simulated hub history.")
    # Yesterday, so no row is ever in the future.
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    parser.add_argument(
        "--end", type=date.fromisoformat, default=yesterday,
        help="last day of the history, as YYYY-MM-DD (default: yesterday)",
    )  # fmt: skip
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--people", type=int, default=400)
    parser.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Generate the history, replace the demo database's contents and print the totals."""
    args = build_parser().parse_args(argv)
    connection_string = os.environ["HISTORY_SQL_CONNECTION"]
    options = HistoryOptions(end=args.end, seed=args.seed, days=args.days, people=args.people)
    try:
        app_id, rules = read_policy(connection_string)
        history = generate_history(options, rules, app_id)
        replace_history(connection_string, history, app_id)
    except (LookupError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "end": args.end.isoformat(),
                "people": len(history.people),
                "events": len(history.events),
                "operations": len(history.operations),
                "runs": len(history.runs),
                "findings": len(history.findings),
                "accounts": len(history.accounts),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
