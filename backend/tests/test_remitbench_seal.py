import json
from pathlib import Path

import pytest

from remitbench.expand import expand_tree
from remitbench.schema import load_cases
from remitbench.seal import (
    ACCESS_LOG_HEADER,
    append_access_log,
    case_fingerprints,
    commitment,
    fingerprint,
    normalize_sentence,
    split_seeds,
    split_sentences,
    text_fingerprints,
)
from scripts.remitbench_seal import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113
COMMITMENT = {
    "schema_version": 1,
    "seed_count": 3,
    "case_count": 20,
    "allocate_cases": 12,
    "review_cases": 8,
    "commitment_sha256": "237b895f5edaaa7ecf99c6e48871f0bab7274bf08085180bcba7fddd4488fa75",
}
ALL = ["EX01", "EX02", "EX03"]


@pytest.fixture
def expanded(tmp_path):
    directory = tmp_path / "expanded"
    expand_tree(EXAMPLES, directory, SEED)
    return directory


def _with_author(cases, seed_id, author_id):
    return [
        case.model_copy(update={"author_id": author_id}) if case.seed_id == seed_id else case
        for case in cases
    ]


def _split_args(expanded, tmp_path, test_out):
    return [
        "split",
        "--expanded", str(expanded),
        "--owner-author", "nobody",
        "--dev-count", "1",
        "--salt", "remitbench-v1",
        "--dev-out", str(tmp_path / "dev"),
        "--test-out", str(test_out),
        "--record", str(tmp_path / "split.json"),
    ]


def _commit_args(test, tmp_path):
    return [
        "commit",
        "--test", str(test),
        "--sealed-on", "2026-12-01",
        "--out", str(tmp_path / "commitment.json"),
        "--fingerprints", str(tmp_path / "fingerprints.json"),
    ]


def test_split_is_by_seed_salted_and_independent_of_input_order(expanded):
    cases = load_cases(expanded)
    assert split_seeds(cases, [], 1, "remitbench-v1") == (["EX02"], ["EX01", "EX03"])
    assert split_seeds(list(reversed(cases)), [], 1, "remitbench-v1") == (["EX02"], ["EX01", "EX03"])
    assert split_seeds(cases, [], 2, "s1") == (["EX02", "EX03"], ["EX01"])
    assert split_seeds(cases, [], 1, "x") == (["EX01"], ["EX02", "EX03"])
    assert split_seeds(cases, [], 0, "s1") == ([], ALL)
    assert split_seeds(cases, [], 9, "s1") == (ALL, [])


def test_owner_seeds_always_go_to_dev(expanded):
    cases = load_cases(expanded)
    assert split_seeds(cases, ["spec"], 0, "s1") == (ALL, [])
    reauthored = _with_author(cases, "EX01", "A7")
    assert split_seeds(reauthored, ["spec"], 2, "x") == (["EX02", "EX03"], ["EX01"])
    assert split_seeds(reauthored, ["A7"], 1, "remitbench-v1") == (["EX01"], ["EX02", "EX03"])


def test_split_needs_an_original_for_every_seed(expanded):
    cases = [case for case in load_cases(expanded) if case.case_id != "EX02.original.0"]
    with pytest.raises(ValueError, match="seed EX02 has no original case"):
        split_seeds(cases, [], 1, "s1")


def test_commitment_of_the_expanded_examples_is_pinned(expanded):
    cases = load_cases(expanded)
    assert commitment(cases) == COMMITMENT
    assert commitment(list(reversed(cases))) == COMMITMENT


def test_commitment_changes_with_any_change(expanded):
    cases = load_cases(expanded)
    first = cases[0]
    changed = first.model_copy(
        update={"gold": first.gold.model_copy(update={"rationale": first.gold.rationale + " "})}
    )
    assert commitment([changed] + cases[1:])["commitment_sha256"] != COMMITMENT["commitment_sha256"]
    without_first = commitment(cases[1:])
    assert without_first["commitment_sha256"] != COMMITMENT["commitment_sha256"]
    assert without_first["case_count"] == 19


def test_sentence_helpers():
    assert split_sentences(
        "Hi team, we have released 1,84,500 today by NEFT. This clears bills A and B.\nRegards, Meenal"
    ) == [
        "Hi team, we have released 1,84,500 today by NEFT.",
        "This clears bills A and B.",
        "Regards, Meenal",
    ]
    assert normalize_sentence('  # "This  clears\tBILLS A and B."  ') == "this clears bills a and b"
    expected = "ac7e186ca226c24f63102b9d4a23e146cc3d92e0f8890c5e6f7ed04d932f3b1a"
    assert fingerprint("This clears bills A and B.") == expected
    assert fingerprint('> "this clears   bills a AND b"') == expected
    assert text_fingerprints("Thanks. Regards, Meenal") == []
    assert len(text_fingerprints("one two three four five")) == 1
    assert text_fingerprints("one two three four") == []


def test_fingerprints_cover_messages_and_narration_but_not_the_rationale(expanded):
    cases = load_cases(expanded)
    prints = case_fingerprints(cases)
    assert len(prints) == 9
    assert prints == sorted(set(prints))
    assert prints[:2] == [
        "05787b698c2f4c19a5e7f139c06aadec57defdc329a76ee5b0ee7312c4785c20",
        "121b004164566b39ff1a433855ec726ce380e34f7351f1949952de5d3bef250b",
    ]
    assert fingerprint("Hi team, we have released 1,84,500 today by NEFT.") in prints
    ex01 = next(case for case in cases if case.case_id == "EX01.original.0")
    assert fingerprint(ex01.gold.rationale) not in prints
    narrated = ex01.model_copy(
        update={
            "emails": [],
            "payment": ex01.payment.model_copy(
                update={"remittance_reference": "pay bills 0412 and 0431 only"}
            ),
        }
    )
    assert case_fingerprints([narrated]) == [fingerprint("pay bills 0412 and 0431 only")]


def test_access_log_appends_rows_and_validates(tmp_path):
    path = tmp_path / "ACCESS_LOG.md"
    append_access_log(path, "2026-12-01", "80fc1d7", "Pre-registered final run, system v1-final")
    append_access_log(
        path, "2026-12-02", "80fc1d7b9f1a9bc0bfc7490aba7d84c2aac7d00e", "  Determinism re-run  "
    )
    expected = (
        ACCESS_LOG_HEADER
        + "| 2026-12-01 | `80fc1d7` | Pre-registered final run, system v1-final |\n"
        + "| 2026-12-02 | `80fc1d7b9f1a9bc0bfc7490aba7d84c2aac7d00e` | Determinism re-run |\n"
    )
    assert path.read_text(encoding="utf-8") == expected
    for date, commit, purpose in (
        ("01-12-2026", "80fc1d7", "Run"),
        ("2026-12-03", "HEAD", "Run"),
        ("2026-12-03", "80fc1d7", " "),
        ("2026-12-03", "80fc1d7", "a | b"),
        ("2026-12-03", "80fc1d7", "first line\nsecond line"),
    ):
        with pytest.raises(ValueError):
            append_access_log(path, date, commit, purpose)
    assert path.read_text(encoding="utf-8") == expected


def test_command_split_commit_verify(expanded, tmp_path, capsys):
    repo = tmp_path / "repo"
    sealed = tmp_path / "sealed"

    assert main(_split_args(expanded, tmp_path, repo / "sealed"), repo_root=repo) == 2
    assert capsys.readouterr().out == "the test split must be stored outside the repository\n"

    assert main(_split_args(expanded, tmp_path, sealed), repo_root=repo) == 0
    assert capsys.readouterr().out.splitlines() == ["dev: 1 seeds, 6 cases", "test: 2 seeds, 14 cases"]
    assert sorted(path.name for path in (tmp_path / "dev").iterdir()) == ["EX02"]
    assert sorted(path.name for path in sealed.iterdir()) == ["EX01", "EX03"]
    assert json.loads((tmp_path / "split.json").read_text(encoding="utf-8")) == {
        "schema_version": 1,
        "salt": "remitbench-v1",
        "dev_count_requested": 1,
        "owner_author_ids": ["nobody"],
        "dev_seed_ids": ["EX02"],
        "dev_case_count": 6,
        "test_seed_count": 2,
        "test_case_count": 14,
    }

    assert main(_split_args(expanded, tmp_path, sealed), repo_root=repo) == 2
    assert capsys.readouterr().out.startswith("refusing to write into a non-empty directory: ")

    assert main(_commit_args(sealed, tmp_path), repo_root=repo) == 0
    record = json.loads((tmp_path / "commitment.json").read_text(encoding="utf-8"))
    assert list(record) == [
        "schema_version",
        "seed_count",
        "case_count",
        "allocate_cases",
        "review_cases",
        "commitment_sha256",
        "sealed_on",
    ]
    assert (
        record["seed_count"],
        record["case_count"],
        record["allocate_cases"],
        record["review_cases"],
        record["sealed_on"],
    ) == (2, 14, 12, 2, "2026-12-01")
    assert capsys.readouterr().out.splitlines() == [
        "sealed 14 cases in 2 seeds",
        f"commitment_sha256: {record['commitment_sha256']}",
        "sentence fingerprints: 9",
    ]
    prints = json.loads((tmp_path / "fingerprints.json").read_text(encoding="utf-8"))
    assert list(prints) == ["schema_version", "min_words", "sha256"]
    assert len(prints["sha256"]) == 9

    assert main(_commit_args(sealed, tmp_path), repo_root=repo) == 2
    assert capsys.readouterr().out.startswith("refusing to overwrite ")

    verify = ["verify", "--test", str(sealed), "--commitment", str(tmp_path / "commitment.json")]
    assert main(verify, repo_root=repo) == 0
    assert capsys.readouterr().out == f"commitment matches: {record['commitment_sha256']}\n"

    path = sealed / "EX03" / "original.0.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["gold"]["rationale"] = raw["gold"]["rationale"] + " Changed."
    path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    assert main(verify, repo_root=repo) == 1
    assert capsys.readouterr().out == "commitment does NOT match\n"


def test_command_refuses_to_split_or_commit_invalid_cases(expanded, tmp_path, capsys):
    path = expanded / "EX02" / "original.0.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["gold"]["review_family"] = "amount_mismatch"
    path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    repo = tmp_path / "repo"

    assert main(_split_args(expanded, tmp_path, tmp_path / "sealed"), repo_root=repo) == 1
    assert capsys.readouterr().out == "refusing to split: 6 validation issues\n"
    assert not (tmp_path / "sealed").exists()

    assert main(_commit_args(expanded, tmp_path), repo_root=repo) == 1
    assert capsys.readouterr().out == "refusing to commit: 6 validation issues\n"
    assert not (tmp_path / "commitment.json").exists()


def test_command_log(tmp_path, capsys):
    path = tmp_path / "ACCESS_LOG.md"
    argv = ["log", "--log", str(path), "--date", "2026-12-01", "--commit", "80fc1d7", "--purpose", "Final run"]
    assert main(argv) == 0
    assert capsys.readouterr().out == "logged access on 2026-12-01\n"
    assert path.read_text(encoding="utf-8").endswith("| 2026-12-01 | `80fc1d7` | Final run |\n")
