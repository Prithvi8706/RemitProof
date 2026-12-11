import re
from pathlib import Path

import pytest

from remitbench.expand import expand_tree
from remitbench.schema import load_cases
from remitbench.scoring import OUTCOMES, check_complete, easy_case_ids, metrics, outcome
from remitbench.systems import SystemDecision, allocate, review, rules_only, run_system, verifier_only


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    destination = tmp_path_factory.mktemp("expanded")
    expand_tree(EXAMPLES, destination, SEED)
    return load_cases(destination)


def _case(cases, case_id):
    return next(case for case in cases if case.case_id == case_id)


def _by_id(decisions):
    return {decision.case_id: decision for decision in decisions}


def _gold_decisions(cases):
    decisions = {}
    for case in cases:
        gold = case.gold
        if gold.decision == "allocate":
            decisions[case.case_id] = allocate(case, gold.customer_id, gold.invoice_ids, gold.credit_ids)
        else:
            decisions[case.case_id] = review(case, "x")
    return decisions


def test_outcome_for_an_allocate_label(cases):
    assert OUTCOMES == ("correct_allocation", "wrong_allocation", "correct_review", "false_escalation")
    ex03 = _case(cases, "EX03.original.0")
    assert outcome(ex03, allocate(ex03, "C-ELMSWOOD", ["EC-3301"], ["CN-88"])) == "correct_allocation"
    assert outcome(ex03, allocate(ex03, "C-ELMSWOOD", ["EC-3301"], [])) == "wrong_allocation"
    assert outcome(ex03, allocate(ex03, "C-ELMSWOOD", ["EC-3301", "EC-3302"], ["CN-88"])) == "wrong_allocation"
    assert outcome(ex03, allocate(ex03, "C-OTHER", ["EC-3301"], ["CN-88"])) == "wrong_allocation"
    assert outcome(ex03, review(ex03, "x")) == "false_escalation"
    ex01 = _case(cases, "EX01.original.0")
    invoices = list(reversed(ex01.gold.invoice_ids))
    assert outcome(ex01, allocate(ex01, ex01.gold.customer_id, invoices, [])) == "correct_allocation"


def test_outcome_for_a_review_label(cases):
    ex02 = _case(cases, "EX02.original.0")
    assert outcome(ex02, review(ex02, "x")) == "correct_review"
    assert outcome(ex02, allocate(ex02, "C-NORTHGATE", ["NG-125"], [])) == "wrong_allocation"


def test_every_case_needs_exactly_one_decision(cases):
    decisions = _gold_decisions(cases)
    check_complete(cases, decisions)
    without = {case_id: decision for case_id, decision in decisions.items() if not case_id.startswith("EX03")}
    with pytest.raises(ValueError, match=re.escape("7 cases have no decision; first: EX03.noise.0")):
        check_complete(cases, without)
    extra = dict(decisions)
    extra["ZZ99"] = SystemDecision("ZZ99", "review", None, (), (), "x")
    with pytest.raises(ValueError, match=re.escape("1 decisions name unknown cases; first: ZZ99")):
        check_complete(cases, extra)


def test_easy_cases_are_those_the_rules_only_baseline_allocates_correctly(cases):
    assert easy_case_ids(cases, _by_id(run_system(rules_only, cases))) == set()
    decisions = _gold_decisions(cases)
    ex02 = _case(cases, "EX02.original.0")
    decisions[ex02.case_id] = allocate(ex02, "C-NORTHGATE", ["NG-125"], [])
    easy = easy_case_ids(cases, decisions)
    assert len(easy) == 12
    assert "EX02.original.0" not in easy
    assert "EX01.twin.0" not in easy


def test_metrics_of_the_verifier_only_system_on_the_expanded_examples(cases):
    result = metrics(cases, _by_id(run_system(verifier_only, cases)))
    assert (result["cases"], result["seeds"], result["gold_allocate"], result["gold_review"]) == (20, 3, 12, 8)
    assert list(result["outcomes"].values()) == [6, 0, 8, 6]
    assert list(result["outcomes"]) == list(OUTCOMES)

    false_authorization = result["false_authorization"]
    assert (false_authorization["k"], false_authorization["n"]) == (0, 20)
    assert false_authorization["rate"] == 0.0
    assert false_authorization["upper_95_one_sided"] == pytest.approx(1 - 0.05 ** (1 / 20), abs=1e-9)
    low, high = false_authorization["interval_95"]
    assert low == pytest.approx(0.0, abs=1e-9)
    assert high == pytest.approx(1 - 0.025 ** (1 / 20), abs=1e-9)
    assert false_authorization["seed_interval_95"] == [0.0, 0.0]
    assert false_authorization["seed_resamples_kept"] == 10000

    automation_error = result["automation_error"]
    assert (automation_error["k"], automation_error["n"]) == (0, 6)
    assert automation_error["seed_resamples_kept"] == 7088

    coverage = result["coverage"]
    assert (coverage["k"], coverage["n"], coverage["rate"]) == (6, 12, 0.5)
    assert coverage["interval_95"] == pytest.approx([0.2537815976, 0.7462184024], abs=1e-8)
    assert coverage["seed_interval_95"] == [0.0, 1.0]
    assert coverage["seed_resamples_kept"] == 9656
    assert "upper_95_one_sided" not in coverage

    correct_review = result["correct_review"]
    assert (correct_review["k"], correct_review["n"]) == (8, 8)
    assert correct_review["interval_95"][1] == 1.0


def test_wrong_allocations_are_counted_against_every_case(cases):
    decisions = _gold_decisions(cases)
    for case_id in ("EX02.original.0", "EX02.noise.0"):
        case = _case(cases, case_id)
        decisions[case_id] = allocate(case, case.customers[0].customer_id, [case.invoices[0].invoice_id], [])
    ex03 = _case(cases, "EX03.original.0")
    decisions[ex03.case_id] = allocate(ex03, "C-ELMSWOOD", ["EC-3301"], [])
    result = metrics(cases, decisions)
    assert list(result["outcomes"].values()) == [11, 3, 6, 0]
    false_authorization = result["false_authorization"]
    assert (false_authorization["k"], false_authorization["n"], false_authorization["rate"]) == (3, 20, 0.15)
    assert (result["automation_error"]["k"], result["automation_error"]["n"]) == (3, 14)
    assert (result["coverage"]["k"], result["coverage"]["n"]) == (11, 12)
    assert (result["correct_review"]["k"], result["correct_review"]["n"]) == (6, 8)
    low, high = false_authorization["seed_interval_95"]
    assert 0.0 <= low <= 0.15 <= high <= 1.0


def test_empty_denominators_give_none(cases):
    result = metrics(cases, _by_id(run_system(rules_only, cases)))
    assert result["automation_error"] is None
    assert result["coverage"]["k"] == 0
    assert result["coverage"]["interval_95"][0] == 0.0
    empty = metrics([], {})
    assert empty["cases"] == 0
    for key in ("false_authorization", "automation_error", "coverage", "correct_review"):
        assert empty[key] is None
    review_cases = [case for case in cases if case.gold.decision == "review"]
    assert metrics(review_cases, _gold_decisions(review_cases))["coverage"] is None


def test_metrics_do_not_depend_on_case_order(cases):
    decisions = _by_id(run_system(verifier_only, cases))
    assert metrics(list(reversed(cases)), decisions) == metrics(cases, decisions)
