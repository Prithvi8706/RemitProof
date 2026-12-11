"""Run a model-free system over benchmark cases, or build the results table from decisions files."""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.report import build_report, render_markdown  # noqa: E402
from remitbench.schema import load_cases  # noqa: E402
from remitbench.systems import (  # noqa: E402
    MODEL_FREE_SYSTEMS,
    SystemDecision,
    read_decisions,
    run_system,
    write_decisions,
)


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


def _table(arguments: argparse.Namespace) -> int:
    out_json = Path(arguments.out_json).resolve()
    out_md = Path(arguments.out_md).resolve()
    for path in (out_json, out_md):
        if path.exists():
            print(f"refusing to overwrite {path}")
            return 2
    files: Dict[str, Path] = {}
    for value in arguments.decisions:
        name, _, file_name = value.partition("=")
        if not name or not file_name or name in files:
            print(f"--decisions must be NAME=FILE with distinct names: {value}")
            return 2
        files[name] = Path(file_name).resolve()
    comparisons: List[Tuple[str, str]] = []
    for value in arguments.compare or []:
        first, _, second = value.partition(":")
        if not first or not second:
            print(f"--compare must be FIRST:SECOND: {value}")
            return 2
        comparisons.append((first, second))
    decisions_by_system: Dict[str, Dict[str, SystemDecision]] = {
        name: read_decisions(path) for name, path in files.items()
    }
    cases = load_cases(Path(arguments.cases).resolve())
    report = build_report(cases, decisions_by_system, comparisons)
    for path, text in ((out_json, json.dumps(report, indent=2) + "\n"), (out_md, render_markdown(report))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    print(f"{len(report['systems'])} systems, {report['case_count']} cases, {report['exception_count']} exceptions")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run a model-free system over RemitBench cases.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Write the decisions of one system over a directory of cases.")
    run.add_argument("--cases", required=True)
    run.add_argument("--system", required=True, choices=sorted(MODEL_FREE_SYSTEMS))
    run.add_argument("--out", required=True)
    table = commands.add_parser("table", help="Build the results table from one decisions file per system.")
    table.add_argument("--cases", required=True)
    table.add_argument("--decisions", action="append", required=True)
    table.add_argument("--compare", action="append")
    table.add_argument("--out-json", required=True)
    table.add_argument("--out-md", required=True)
    arguments = parser.parse_args(argv)
    if arguments.command == "run":
        return _run(arguments)
    return _table(arguments)


if __name__ == "__main__":
    sys.exit(main())
