import argparse
import sys
from pathlib import Path
from typing import List, Optional


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.schema import load_cases  # noqa: E402
from remitbench.systems import MODEL_FREE_SYSTEMS, run_system, write_decisions  # noqa: E402


def _run(arguments: argparse.Namespace) -> int:
    out = Path(arguments.out).resolve()
    if out.exists():
        print(f"refusing to overwrite {out}")
        return 2
    cases = load_cases(Path(arguments.cases).resolve())
    decisions = run_system(MODEL_FREE_SYSTEMS[arguments.system], cases)
    write_decisions(out, decisions)
    allocations = sum(1 for decision in decisions if decision.action == "allocate")
    reviews = len(decisions) - allocations
    print(f"{arguments.system}: {len(decisions)} decisions, {allocations} allocate, {reviews} review")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a model-free system over RemitBench cases.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Write the decisions of one system over a directory of cases.")
    run.add_argument("--cases", required=True)
    run.add_argument("--system", required=True, choices=sorted(MODEL_FREE_SYSTEMS))
    run.add_argument("--out", required=True)
    arguments = parser.parse_args(argv)
    return _run(arguments)


if __name__ == "__main__":
    sys.exit(main())
