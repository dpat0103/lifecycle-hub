"""Command line for the simulated HR system.

Run through PowerShell with the local settings loaded, for example
``pwsh scripts/hr.ps1 hire --department ENG --job IC2``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import asdict

from hrsim.actions import HrActions
from hrsim.nightly_file import BAD_ROW_KINDS


def _print(value: object) -> None:
    print(json.dumps(value, indent=2, default=str))


def build_parser() -> argparse.ArgumentParser:
    """The argument parser for every hrsim command."""
    parser = argparse.ArgumentParser(prog="hrsim", description="Simulated HR system of record.")
    commands = parser.add_subparsers(dest="command", required=True)

    seed = commands.add_parser("seed", help="replace the HR population with synthetic workers")
    seed.add_argument("--workers", type=int, default=40)
    seed.add_argument("--seed", type=int, default=42)

    commands.add_parser("list", help="list every worker")

    hire = commands.add_parser("hire", help="hire a new worker starting today")
    hire.add_argument("--department", required=True)
    hire.add_argument("--job", required=True)
    hire.add_argument("--first-name")
    hire.add_argument("--last-name")
    hire.add_argument("--manager")
    hire.add_argument(
        "--no-directory-account",
        action="store_true",
        help="skip creating the directory account (a directory mismatch)",
    )

    transfer = commands.add_parser("transfer", help="move a worker to another department")
    transfer.add_argument("worker_id")
    transfer.add_argument("--department", required=True)
    transfer.add_argument("--job")

    terminate = commands.add_parser("terminate", help="terminate a worker today")
    terminate.add_argument("worker_id")

    rehire = commands.add_parser("rehire", help="bring a terminated worker back today")
    rehire.add_argument("worker_id")
    rehire.add_argument("--department")
    rehire.add_argument("--job")

    leave = commands.add_parser("leave", help="start or end a leave of absence")
    leave.add_argument("worker_id")
    leave.add_argument("--end", action="store_true", help="end the leave instead of starting it")

    drop = commands.add_parser("drop-file", help="upload the nightly HR file")
    drop.add_argument(
        "--bad-row",
        action="append",
        default=[],
        choices=BAD_ROW_KINDS,
        help="add one bad row of this kind (repeatable)",
    )
    serve = commands.add_parser("serve", help="serve the HR simulator web page on localhost")
    serve.add_argument("--port", type=int, default=int(os.environ.get("HRSIM_PORT", "7080")))
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command and print its result as JSON."""
    args = build_parser().parse_args(argv)
    actions = HrActions.from_environment()
    try:
        if args.command == "seed":
            workers = actions.seed(args.workers, args.seed)
            _print({"seeded": len(workers)})
        elif args.command == "list":
            _print([w.as_json() for w in actions.database.list_workers()])
        elif args.command == "hire":
            worker = actions.hire(
                args.department,
                args.job,
                args.first_name,
                args.last_name,
                args.manager,
                not args.no_directory_account,
            )
            _print(asdict(worker))
        elif args.command == "transfer":
            _print(asdict(actions.transfer(args.worker_id, args.department, args.job)))
        elif args.command == "terminate":
            _print(asdict(actions.terminate(args.worker_id)))
        elif args.command == "rehire":
            _print(asdict(actions.rehire(args.worker_id, args.department, args.job)))
        elif args.command == "leave":
            _print(asdict(actions.set_leave(args.worker_id, on_leave=not args.end)))
        elif args.command == "serve":
            from hrsim.web import serve as serve_page

            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
            serve_page(actions, args.port)
        elif args.command == "drop-file":
            name, text = actions.drop_nightly_file(args.bad_row)
            _print({"blob": name, "rows": text.count("\n") - 1})
    except (LookupError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
