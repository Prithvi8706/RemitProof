import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.schema import load_cases, write_case  # noqa: E402
from remitbench.seal import (  # noqa: E402
    append_access_log,
    case_fingerprints,
    commitment,
    split_seeds,
    write_json,
)
from remitbench.validate import validate_cases  # noqa: E402


def _inside(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _non_empty(path: Path) -> bool:
    return path.exists() and any(path.iterdir())


def _split(arguments: argparse.Namespace, repo_root: Path) -> int:
    test_out = Path(arguments.test_out).resolve()
    if _inside(test_out, repo_root.resolve()):
        print("the test split must be stored outside the repository")
        return 2
    dev_out = Path(arguments.dev_out).resolve()
    for path in (dev_out, test_out):
        if _non_empty(path):
            print(f"refusing to write into a non-empty directory: {path}")
            return 2
    cases = load_cases(Path(arguments.expanded).resolve())
    issues = validate_cases(cases)
    if issues:
        print(f"refusing to split: {len(issues)} validation issues")
        return 1
    dev_seed_ids, test_seed_ids = split_seeds(
        cases, arguments.owner_author, arguments.dev_count, arguments.salt
    )
    dev_seeds = set(dev_seed_ids)
    dev_case_count = 0
    test_case_count = 0
    for case in cases:
        name = f"{case.variant.kind}.{case.variant.index}.json"
        if case.seed_id in dev_seeds:
            write_case(case, dev_out / case.seed_id / name)
            dev_case_count += 1
        else:
            write_case(case, test_out / case.seed_id / name)
            test_case_count += 1
    write_json(
        Path(arguments.record).resolve(),
        {
            "schema_version": 1,
            "salt": arguments.salt,
            "dev_count_requested": arguments.dev_count,
            "owner_author_ids": sorted(arguments.owner_author),
            "dev_seed_ids": dev_seed_ids,
            "dev_case_count": dev_case_count,
            "test_seed_count": len(test_seed_ids),
            "test_case_count": test_case_count,
        },
    )
    print(f"dev: {len(dev_seed_ids)} seeds, {dev_case_count} cases")
    print(f"test: {len(test_seed_ids)} seeds, {test_case_count} cases")
    return 0


def _commit(arguments: argparse.Namespace) -> int:
    out = Path(arguments.out).resolve()
    fingerprints = Path(arguments.fingerprints).resolve()
    for path in (out, fingerprints):
        if path.exists():
            print(f"refusing to overwrite {path}")
            return 2
    cases = load_cases(Path(arguments.test).resolve())
    issues = validate_cases(cases)
    if issues:
        print(f"refusing to commit: {len(issues)} validation issues")
        return 1
    record = commitment(cases)
    record["sealed_on"] = arguments.sealed_on
    prints = case_fingerprints(cases)
    write_json(out, record)
    write_json(fingerprints, {"schema_version": 1, "min_words": 5, "sha256": prints})
    print(f"sealed {record['case_count']} cases in {record['seed_count']} seeds")
    print(f"commitment_sha256: {record['commitment_sha256']}")
    print(f"sentence fingerprints: {len(prints)}")
    return 0


def _verify(arguments: argparse.Namespace) -> int:
    recorded = json.loads(Path(arguments.commitment).resolve().read_text(encoding="utf-8"))
    computed = commitment(load_cases(Path(arguments.test).resolve()))
    if all(key in recorded and recorded[key] == value for key, value in computed.items()):
        print(f"commitment matches: {computed['commitment_sha256']}")
        return 0
    print("commitment does NOT match")
    return 1


def _log(arguments: argparse.Namespace) -> int:
    append_access_log(Path(arguments.log).resolve(), arguments.date, arguments.commit, arguments.purpose)
    print(f"logged access on {arguments.date}")
    return 0


def main(argv: Optional[List[str]] = None, repo_root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description="Split, seal, verify and log the RemitBench test split.")
    commands = parser.add_subparsers(dest="command", required=True)

    split = commands.add_parser("split", help="Divide expanded cases into development and test, by seed.")
    split.add_argument("--expanded", required=True)
    split.add_argument("--owner-author", action="append", required=True)
    split.add_argument("--dev-count", type=int, required=True)
    split.add_argument("--salt", required=True)
    split.add_argument("--dev-out", required=True)
    split.add_argument("--test-out", required=True)
    split.add_argument("--record", required=True)

    seal = commands.add_parser("commit", help="Write the commitment and the sentence fingerprints.")
    seal.add_argument("--test", required=True)
    seal.add_argument("--sealed-on", required=True)
    seal.add_argument("--out", required=True)
    seal.add_argument("--fingerprints", required=True)

    verify = commands.add_parser("verify", help="Recompute the commitment and compare.")
    verify.add_argument("--test", required=True)
    verify.add_argument("--commitment", required=True)

    log = commands.add_parser("log", help="Append one row to the access log.")
    log.add_argument("--log", required=True)
    log.add_argument("--date", required=True)
    log.add_argument("--commit", required=True)
    log.add_argument("--purpose", required=True)

    arguments = parser.parse_args(argv)
    if arguments.command == "split":
        return _split(arguments, repo_root)
    if arguments.command == "commit":
        return _commit(arguments)
    if arguments.command == "verify":
        return _verify(arguments)
    return _log(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
