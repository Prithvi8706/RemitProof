import json
from pathlib import Path

import pytest

from remitbench.expand import expand_tree
from remitbench.recorder import record_run
from remitbench.schema import load_cases
from remitbench.systems import review, verifier_only
from scripts.remitbench_record import MODEL_SYSTEMS, build_system, main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113
CASES_SHA256 = "237b895f5edaaa7ecf99c6e48871f0bab7274bf08085180bcba7fddd4488fa75"
VERIFIER_ONLY_SHA256 = "cbad84ffa860a6ff49372668c4f2e3d5b5c2cd5a158ddf5d396e762c51eca9cb"
HOST = "http://user:secret@model.example:11434"


@pytest.fixture(scope="module")
def expanded(tmp_path_factory):
    destination = tmp_path_factory.mktemp("expanded")
    expand_tree(EXAMPLES, destination, SEED)
    return destination


def test_a_deterministic_system_is_recorded_with_identical_runs(expanded, tmp_path):
    cases = load_cases(expanded)
    out = tmp_path / "run"
    manifest = record_run("verifier_only", verifier_only, cases, out, 2, {"model": None}, "80fc1d7", "2026-12-01")
    expected = {
        "manifest_version": 1,
        "system": "verifier_only",
        "code_commit": "80fc1d7",
        "recorded_on": "2026-12-01",
        "case_count": 20,
        "seed_count": 3,
        "cases_sha256": CASES_SHA256,
        "repeats": 2,
        "decision_files": [
            {"file": "verifier_only.run1.jsonl", "sha256": VERIFIER_ONLY_SHA256},
            {"file": "verifier_only.run2.jsonl", "sha256": VERIFIER_ONLY_SHA256},
        ],
        "deterministic": True,
        "differing_case_count": 0,
        "provenance": {"model": None},
    }
    assert manifest == expected
    assert list(manifest) == list(expected)
    assert sorted(path.name for path in out.iterdir()) == [
        "verifier_only.manifest.json",
        "verifier_only.run1.jsonl",
        "verifier_only.run2.jsonl",
    ]
    stored = json.loads((out / "verifier_only.manifest.json").read_text(encoding="utf-8"))
    assert stored == manifest
    assert list(stored) == list(manifest)
    assert len((out / "verifier_only.run2.jsonl").read_text(encoding="utf-8").splitlines()) == 20


def test_a_system_that_changes_its_mind_is_reported(expanded, tmp_path):
    cases = load_cases(expanded)
    calls = []

    def fickle(case):
        calls.append(case.case_id)
        if case.seed_id == "EX02" and len(calls) > 40:
            return review(case, "second thoughts")
        return review(case, "steady")

    manifest = record_run("fickle", fickle, cases, tmp_path / "run", 3, {"model": None}, "80fc1d7", "2026-12-01")
    assert manifest["deterministic"] is False
    assert manifest["differing_case_count"] == 6
    hashes = [entry["sha256"] for entry in manifest["decision_files"]]
    assert hashes[0] == hashes[1]
    assert hashes[2] != hashes[0]


def test_recording_needs_two_runs_and_an_empty_directory(expanded, tmp_path):
    cases = load_cases(expanded)
    fresh = tmp_path / "fresh"
    with pytest.raises(ValueError, match="repeats must be at least 2: one run cannot show determinism"):
        record_run("verifier_only", verifier_only, cases, fresh, 1, {"model": None}, "80fc1d7", "2026-12-01")
    assert not fresh.exists()
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "note.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="refusing to write into a non-empty directory"):
        record_run("verifier_only", verifier_only, cases, occupied, 2, {"model": None}, "80fc1d7", "2026-12-01")


def test_model_systems_need_a_model_and_a_digest():
    system, provenance = build_system("rules_only", None, None, HOST)
    assert callable(system)
    assert provenance == {"model": None}
    for name in MODEL_SYSTEMS:
        with pytest.raises(ValueError, match=f"--model and --model-digest are required for {name}"):
            build_system(name, "some-model", None, HOST)
    for name in ("llm_abstain", "basic_validation"):
        system, provenance = build_system(name, "some-model", "sha256:abc", HOST)
        assert callable(system)
        assert provenance["model_digest"] == "sha256:abc"
        if name == "basic_validation":
            assert "host" not in provenance


def test_command_line(expanded, tmp_path, capsys):
    out = tmp_path / "run"
    valid = [
        "--cases",
        str(expanded),
        "--system",
        "verifier_only",
        "--out",
        str(out),
        "--code-commit",
        "80fc1d7",
        "--recorded-on",
        "2026-12-01",
    ]
    assert main(valid) == 0
    assert capsys.readouterr().out.strip() == "verifier_only: 2 runs of 20 cases, deterministic: yes (0 differing)"
    assert main(valid) == 2
    assert capsys.readouterr().out.startswith("refusing to write into a non-empty directory: ")

    other = tmp_path / "other"
    base = ["--cases", str(expanded), "--out", str(other)]
    assert main(base + ["--system", "verifier_only", "--code-commit", "HEAD", "--recorded-on", "2026-12-01"]) == 2
    assert capsys.readouterr().out.strip() == "--code-commit must be 7 to 40 lowercase hex characters"
    assert main(base + ["--system", "verifier_only", "--code-commit", "80fc1d7", "--recorded-on", "today"]) == 2
    assert capsys.readouterr().out.strip() == "--recorded-on must be YYYY-MM-DD"
    abstain = ["--system", "llm_abstain", "--code-commit", "80fc1d7", "--recorded-on", "2026-12-01", "--model", "m"]
    assert main(base + abstain) == 2
    assert capsys.readouterr().out.strip() == "--model and --model-digest are required for llm_abstain"
    assert not other.exists()
