"""Records repeated runs of one system and a manifest of what was run."""

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Sequence

from remitbench.schema import BenchCase
from remitbench.seal import commitment
from remitbench.systems import System, SystemDecision, dump_decisions, run_system


MANIFEST_VERSION = 1


def record_run(
    name: str,
    system: System,
    cases: Sequence[BenchCase],
    out_dir: Path,
    repeats: int,
    provenance: Dict[str, object],
    code_commit: str,
    recorded_on: str,
) -> dict:
    if repeats < 2:
        raise ValueError("repeats must be at least 2: one run cannot show determinism")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise ValueError(f"refusing to write into a non-empty directory: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    runs: List[Dict[str, SystemDecision]] = []
    decision_files = []
    for number in range(1, repeats + 1):
        decisions = run_system(system, cases)
        text = dump_decisions(decisions)
        file_name = f"{name}.run{number}.jsonl"
        (out_dir / file_name).write_bytes(text.encode("utf-8"))
        decision_files.append({"file": file_name, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
        runs.append({decision.case_id: decision for decision in decisions})

    first = runs[0]
    differing = sorted(
        case_id for case_id in first if any(later.get(case_id) != first[case_id] for later in runs[1:])
    )
    sealed = commitment(cases)
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "system": name,
        "code_commit": code_commit,
        "recorded_on": recorded_on,
        "case_count": sealed["case_count"],
        "seed_count": sealed["seed_count"],
        "cases_sha256": sealed["commitment_sha256"],
        "repeats": repeats,
        "decision_files": decision_files,
        "deterministic": not differing,
        "differing_case_count": len(differing),
        "provenance": provenance,
    }
    (out_dir / f"{name}.manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return manifest
