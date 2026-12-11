import hashlib
import json
import re
from pathlib import Path

import pytest

from app.models import InvestigationProposal
from remitbench.adapter import run_case
from remitbench.expand import expand_tree
from remitbench.schema import BenchCase, load_case, load_cases
from remitbench.systems import (
    ACTIONS,
    MODEL_FREE_SYSTEMS,
    SystemDecision,
    allocate,
    decision_from_result,
    dump_decisions,
    proposal_pipeline,
    read_decisions,
    review,
    rules_only,
    run_system,
    verifier_only,
    write_decisions,
)
from scripts.remitbench_eval import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113
DECISIONS_SHA256 = {
    "rules_only": "9666a007fda823b26882ce4b0ee175e6649a495fd2c4760fa1f5dfee8a88a066",
    "verifier_only": "cbad84ffa860a6ff49372668c4f2e3d5b5c2cd5a158ddf5d396e762c51eca9cb",
}
KEY_ORDER = ["case_id", "action", "customer_id", "invoice_ids", "credit_ids", "reason"]


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    destination = tmp_path_factory.mktemp("expanded")
    expand_tree(EXAMPLES, destination, SEED)
    return load_cases(destination)


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


def _plain_case():
    data = _example("EX02").model_dump(mode="json")
    data["payment"]["payer_name"] = "Northgate Hardware LLP"
    data["invoices"] = [invoice for invoice in data["invoices"] if invoice["invoice_id"] == "NG-125"]
    data["gold"] = {
        "decision": "allocate",
        "customer_id": "C-NORTHGATE",
        "invoice_ids": ["NG-125"],
        "credit_ids": [],
        "review_family": None,
        "rationale": "Only NG-125 is open and it equals the amount received.",
    }
    return BenchCase.model_validate(data)


def test_decision_constructors():
    case = _example("EX01")
    assert allocate(case, "C-1", ["B", "A"], ["Z", "Y"]) == SystemDecision(
        "EX01.original.0", "allocate", "C-1", ("A", "B"), ("Y", "Z"), None
    )
    assert review(case, "why") == SystemDecision("EX01.original.0", "review", None, (), (), "why")
    assert sorted(MODEL_FREE_SYSTEMS) == ["rules_only", "verifier_only"]


@pytest.mark.parametrize("name,allocations", [("rules_only", 0), ("verifier_only", 6)])
def test_model_free_systems_on_the_expanded_examples_are_pinned(cases, name, allocations):
    decisions = run_system(MODEL_FREE_SYSTEMS[name], cases)
    assert [decision.case_id for decision in decisions] == [case.case_id for case in cases]
    assert sum(1 for decision in decisions if decision.action == "allocate") == allocations
    digest = hashlib.sha256(dump_decisions(decisions).encode("utf-8")).hexdigest()
    assert digest == DECISIONS_SHA256[name]


def test_rules_only_reports_the_baseline_reason_and_allocates_a_plain_exact_payment(cases):
    reasons = {rules_only(case).reason for case in cases}
    assert reasons == {
        "multiple_financial_allocations",
        "payer_not_deterministically_mapped",
        "no_unique_safe_allocation",
    }
    expected = SystemDecision("EX02.original.0", "allocate", "C-NORTHGATE", ("NG-125",), (), None)
    assert rules_only(_plain_case()) == expected
    assert verifier_only(_plain_case()) == expected


def test_proposal_pipeline_runs_the_given_investigator():
    case = _example("EX03")

    class CountingInvestigator:
        def __init__(self):
            self.calls = 0

        def investigate(self, bundle):
            self.calls += 1
            return InvestigationProposal(
                payment_id=bundle.payment.payment_id,
                proposed_customer="C-ELMSWOOD",
                invoice_ids=["EC-3301"],
                credit_ids=["CN-88"],
                evidence_ids=["C-ELMSWOOD"],
            )

    investigator = CountingInvestigator()
    decision = proposal_pipeline(investigator)(case)
    assert investigator.calls == 1
    assert decision == decision_from_result(case, run_case(case, CountingInvestigator()))
    assert decision.action in ACTIONS


def test_run_system_sorts_and_rejects_a_malformed_decision(cases):
    decisions = run_system(verifier_only, list(reversed(cases)))
    assert [decision.case_id for decision in decisions] == sorted(case.case_id for case in cases)

    def wrong_case(case):
        return SystemDecision("other", "review", None, (), (), "x")

    with pytest.raises(ValueError, match=re.escape("EX01.noise.0: the system returned a malformed decision")):
        run_system(wrong_case, cases)

    def wrong_action(case):
        return SystemDecision(case.case_id, "resolve", None, (), (), None)

    with pytest.raises(ValueError, match="malformed decision"):
        run_system(wrong_action, cases)


def test_decisions_file_format_and_round_trip(cases, tmp_path):
    decisions = run_system(verifier_only, cases)
    text = dump_decisions(list(reversed(decisions)))
    assert text.endswith("\n")
    lines = text.splitlines()
    assert len(lines) == 20
    assert list(json.loads(lines[0])) == KEY_ORDER
    assert [json.loads(line)["case_id"] for line in lines] == [case.case_id for case in cases]
    path = tmp_path / "nested" / "decisions.jsonl"
    write_decisions(path, decisions)
    assert read_decisions(path) == {decision.case_id: decision for decision in decisions}


def test_decisions_file_holds_no_gold_and_no_message_text(cases):
    text = dump_decisions(run_system(verifier_only, cases))
    for case in cases:
        assert case.gold.rationale not in text
        for email in case.emails:
            assert email.body not in text


def _line(**changes):
    record = {
        "case_id": "A",
        "action": "review",
        "customer_id": None,
        "invoice_ids": [],
        "credit_ids": [],
        "reason": "x",
    }
    record.update(changes)
    return json.dumps(record) + "\n"


@pytest.mark.parametrize(
    "line,message",
    [(_line(gold="allocate"), "line 1: unexpected keys"), (_line(action="resolve"), "line 1: unknown action")],
)
def test_read_decisions_rejects_bad_lines(tmp_path, line, message):
    path = tmp_path / "decisions.jsonl"
    path.write_text(line, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_decisions(path)


def test_read_decisions_rejects_a_second_decision_and_skips_blank_lines(tmp_path):
    path = tmp_path / "decisions.jsonl"
    path.write_text(_line() + "   \n", encoding="utf-8")
    assert len(read_decisions(path)) == 1
    path.write_text(_line() + _line(), encoding="utf-8")
    with pytest.raises(ValueError, match="line 2: second decision for A"):
        read_decisions(path)


def test_command_run(tmp_path, capsys):
    out = tmp_path / "decisions.jsonl"
    argv = ["run", "--cases", str(EXAMPLES), "--system", "verifier_only", "--out", str(out)]
    assert main(argv) == 0
    assert capsys.readouterr().out.strip() == "verifier_only: 3 decisions, 1 allocate, 2 review"
    assert sorted(read_decisions(out)) == ["EX01.original.0", "EX02.original.0", "EX03.original.0"]
    assert main(argv) == 2
    assert capsys.readouterr().out.startswith("refusing to overwrite ")
