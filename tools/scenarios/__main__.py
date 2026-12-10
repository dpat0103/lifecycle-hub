"""Run demo scenarios against the running local system.

Usage::

    python -m scenarios            # all nine, in order
    python -m scenarios joiner drift

Prints PASS or FAIL per scenario with what it saw, and exits non-zero if any
failed. scripts/run-scenarios.ps1 sets up the environment and calls this.
"""

from __future__ import annotations

import argparse
import sys
import time

from scenarios.scenarios import SCENARIOS
from scenarios.system import ScenarioError, System


def main(argv: list[str] | None = None) -> int:
    """Run the named scenarios, or all of them; return the process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m scenarios", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "names", nargs="*", metavar="scenario", help=f"any of: {', '.join(SCENARIOS)}"
    )
    args = parser.parse_args(argv)
    unknown = [n for n in args.names if n not in SCENARIOS]
    if unknown:
        parser.error(f"unknown scenario {', '.join(unknown)}; choose from {', '.join(SCENARIOS)}")
    names = args.names or list(SCENARIOS)

    system = System(log=lambda line: print(line, flush=True))
    failures = 0
    try:
        system.require_running()
        system.settle()
        for number, name in enumerate(names, start=1):
            scenario = SCENARIOS[name]
            print(f"[{number}/{len(names)}] {name}: {(scenario.__doc__ or '').strip()}", flush=True)
            started = time.monotonic()
            try:
                outcome = scenario(system)
            except ScenarioError as error:
                failures += 1
                print(f"  FAIL ({time.monotonic() - started:.0f}s): {error}", flush=True)
            else:
                print(f"  PASS ({time.monotonic() - started:.0f}s): {outcome}", flush=True)
    except ScenarioError as error:
        print(f"FAIL: {error}", flush=True)
        return 2
    finally:
        system.close()
    print(f"\n{len(names) - failures} of {len(names)} scenarios passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
