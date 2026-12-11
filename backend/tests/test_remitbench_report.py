import hashlib
import json
import re
from pathlib import Path

import pytest

from remitbench.expand import expand_tree
from remitbench.report import REFERENCE_SYSTEM, SCOPES, build_report, render_markdown
from remitbench.schema import load_cases
from remitbench.systems import MODEL_FREE_SYSTEMS, allocate, review, run_system, write_decisions
from scripts.remitbench_eval import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113
REPORT_SHA256 = "01eeac1cd28167b11824bf8f23a7053ed5f3555f2c78a0449ae5dbde19231b96"
MARKDOWN_SHA256 = "3fac89b12631ebfb728a82979f69f8a648b23dfa3acf4563018575dbc955b605"
REPORT_KEYS = [
    "report_version",
    "case_count",
    "seed_count",
    "easy_count",
    "exception_count",
    "systems",
    "scopes",
    "exceptions_by_variant_kind",
    "exceptions_by_gold_decision",
    "comparisons",
]


@pytest.fixture(scope="module")
def expanded(tmp_path_factory):
    destination = tmp_path_factory.mktemp("expanded")
    expand_tree(EXAMPLES, destination, SEED)
    return destination


@pytest.fixture(scope="module")
def cases(expanded):
    return load_cases(expanded)


@pytest.fixture(scope="module")
def real(cases):
    return {
        name: {decision.case_id: decision for decision in run_system(system, cases)}
        for name, system in MODEL_FREE_SYSTEMS.items()
    }


def _gold(cases, only_seed=None):
    decisions = {}
    for case in cases:
        gold = case.gold
        if gold.decision == "allocate" and (only_seed is None or case.seed_id == only_seed):
            decisions[case.case_id] = allocate(case, gold.customer_id, gold.invoice_ids, gold.credit_ids)
        else:
            decisions[case.case_id] = review(case, "x")
    return decisions


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_report_on_the_expanded_examples_is_pinned(cases, real):
    report = build_report(list(reversed(cases)), real, [("verifier_only", "rules_only")])
    assert list(report) == REPORT_KEYS
    summary = (
        report["report_version"],
        report["case_count"],
        report["seed_count"],
        report["easy_count"],
        report["exception_count"],
    )
    assert summary == (1, 20, 3, 0, 20)
    assert report["systems"] == ["rules_only", "verifier_only"]
    assert list(report["scopes"]) == list(SCOPES)
    assert list(report["exceptions_by_variant_kind"]) == ["original", "resample", "twin", "noise"]
    assert list(report["exceptions_by_gold_decision"]) == ["allocate", "review"]
    assert _sha256(json.dumps(report, indent=2) + "\n") == REPORT_SHA256
    assert _sha256(render_markdown(report)) == MARKDOWN_SHA256


def test_the_reference_system_is_required(cases, real):
    assert REFERENCE_SYSTEM == "rules_only"
    with pytest.raises(
        ValueError, match=re.escape("decisions for rules_only are required: they define the easy cases")
    ):
        build_report(cases, {"verifier_only": real["verifier_only"]})


def test_incomplete_decisions_and_unknown_comparisons_are_rejected(cases, real):
    partial = {
        case_id: decision for case_id, decision in real["verifier_only"].items() if not case_id.startswith("EX03")
    }
    with pytest.raises(
        ValueError, match=re.escape("verifier_only: 7 cases have no decision; first: EX03.noise.0")
    ):
        build_report(cases, {"rules_only": real["rules_only"], "verifier_only": partial})
    with pytest.raises(ValueError, match="comparison names unknown system oracle"):
        build_report(cases, real, [("verifier_only", "oracle")])


def test_scopes_split_the_cases_by_what_the_reference_system_gets_right(cases, real):
    decisions = {
        "rules_only": _gold(cases, only_seed="EX03"),
        "perfect": _gold(cases),
        "verifier_only": real["verifier_only"],
    }
    report = build_report(cases, decisions)
    assert (report["easy_count"], report["exception_count"]) == (6, 14)
    for name in decisions:
        sizes = [report["scopes"][scope][name]["cases"] for scope in SCOPES]
        assert sizes == [14, 6, 20]
    assert report["scopes"]["easy"]["rules_only"]["outcomes"]["correct_allocation"] == 6
    assert list(report["scopes"]["exceptions"]["perfect"]["outcomes"].values()) == [6, 0, 8, 0]
    assert list(report["scopes"]["exceptions"]["verifier_only"]["outcomes"].values()) == [0, 0, 8, 6]
    kinds = report["exceptions_by_variant_kind"]
    assert sum(kinds[kind]["perfect"]["cases"] for kind in kinds) == 14
    assert kinds["twin"]["perfect"]["cases"] == 2
    assert kinds["twin"]["perfect"]["coverage"] is None
    assert report["exceptions_by_gold_decision"]["allocate"]["perfect"]["cases"] == 6
    assert report["comparisons"] == []


def test_paired_comparisons_count_discordant_cases_and_apply_holm(cases, real):
    careless = _gold(cases)
    for case in cases:
        if case.seed_id == "EX02" and case.gold.decision == "review":
            careless[case.case_id] = allocate(
                case, case.customers[0].customer_id, [case.invoices[0].invoice_id], []
            )
    decisions = {
        "rules_only": real["rules_only"],
        "verifier_only": real["verifier_only"],
        "perfect": _gold(cases),
        "careless": careless,
    }
    report = build_report(
        cases,
        decisions,
        [("perfect", "verifier_only"), ("careless", "verifier_only"), ("perfect", "careless")],
    )
    first, second, third = report["comparisons"]
    assert first["correct"] == {"first_only": 6, "second_only": 0, "p": 0.03125, "p_holm": 0.09375}
    assert first["wrong_allocation"] == {"first_only": 0, "second_only": 0, "p": 1.0, "p_holm": 1.0}
    assert (second["correct"]["first_only"], second["correct"]["second_only"]) == (6, 6)
    assert second["correct"]["p"] == 1.0
    assert second["wrong_allocation"] == {"first_only": 6, "second_only": 0, "p": 0.03125, "p_holm": 0.09375}
    assert third["correct"] == first["correct"]
    assert third["wrong_allocation"]["second_only"] == 6


def test_markdown_lists_every_system_in_every_table(cases, real):
    text = render_markdown(build_report(cases, real))
    assert text.startswith(
        "# RemitBench results table\n\n20 cases from 3 seeds. 0 easy cases, 20 exceptions.\n"
    )
    assert text.endswith("None requested.\n")
    assert text.count("| rules_only |") == 9
    assert text.count("| verifier_only |") == 9
    assert (
        "| verifier_only | 20 | 6 | 0 | 8 | 6 | 0/20 = 0.0% (at most 13.9%) | 0.0% to 0.0%"
        " | 6/12 = 50.0% (25.4% to 74.6%) | 0.0% to 100.0% |"
    ) in text
    assert "| rules_only | 0 | 0 | 0 | 0 | 0 | n/a | n/a | n/a | n/a |" in text
    compared = render_markdown(build_report(cases, real, [("verifier_only", "rules_only")]))
    assert "| verifier_only | rules_only | Correct decision | 6 | 0 | 0.0312 | 0.0312 |" in compared
    assert "| verifier_only | rules_only | Wrong allocation | 0 | 0 | 1.0000 | 1.0000 |" in compared


def test_command_table(expanded, cases, real, tmp_path, capsys):
    rules_file = tmp_path / "rules_only.jsonl"
    verifier_file = tmp_path / "verifier_only.jsonl"
    write_decisions(rules_file, list(real["rules_only"].values()))
    write_decisions(verifier_file, list(real["verifier_only"].values()))
    out_json = tmp_path / "out" / "table.json"
    out_md = tmp_path / "out" / "table.md"
    outputs = ["--out-json", str(out_json), "--out-md", str(out_md)]
    valid = [
        "table",
        "--cases",
        str(expanded),
        "--decisions",
        f"rules_only={rules_file}",
        "--decisions",
        f"verifier_only={verifier_file}",
    ]

    bad_decisions = ["table", "--cases", str(expanded), "--decisions", "rules_only"] + outputs
    assert main(bad_decisions) == 2
    assert capsys.readouterr().out.strip() == "--decisions must be NAME=FILE with distinct names: rules_only"

    assert main(valid + ["--compare", "verifier_only"] + outputs) == 2
    assert capsys.readouterr().out.strip() == "--compare must be FIRST:SECOND: verifier_only"
    assert not out_json.exists()

    assert main(valid + ["--compare", "verifier_only:rules_only"] + outputs) == 0
    assert capsys.readouterr().out.strip() == "2 systems, 20 cases, 20 exceptions"
    assert _sha256(out_json.read_bytes().decode("utf-8")) == REPORT_SHA256
    assert _sha256(out_md.read_bytes().decode("utf-8")) == MARKDOWN_SHA256

    assert main(valid + outputs) == 2
    assert capsys.readouterr().out.startswith("refusing to overwrite ")
