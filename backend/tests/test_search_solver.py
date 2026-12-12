import ast
from collections import Counter
from decimal import Decimal
from pathlib import Path

from hypothesis import given

import app.services.search as search_module
from app.models import Customer
from app.services.alternative_finder import find_valid_alternatives
from app.services.pipeline import process_payment
from app.services.proof_set import build_proof_set
from app.services.search import (
    ALTERNATIVE_LIMIT,
    CREDITS_PER_INVOICE_LIMIT,
    DETAIL_ALTERNATIVE_LIMIT,
    DETAIL_NODE_BUDGET,
    INVOICE_SEARCH_LIMIT,
    NODE_BUDGET,
    search,
)
from app.utils.loaders import Dataset, load_dataset
from tests.test_pipeline_search import MustNotBeCalled, _dataset
from tests.test_pipeline_search import _invoice as _pipeline_invoice
from tests.test_search import (
    ACME,
    BOREALIS,
    _assert_well_formed,
    _credit,
    _filler,
    _invoice,
    _keys,
    _payment,
    _proof_set,
)
from tests.test_search_properties import PROPERTY_SETTINGS, ledgers


REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "backend" / "app"


def _json(alternatives):
    return [alternative.model_dump(mode="json") for alternative in alternatives]


def _equal_invoices(count, amount="100.00"):
    return [_invoice(f"INV_{index:02d}", amount) for index in range(count)]


def _must_not_run(*_args, **_kwargs):
    raise AssertionError("the solver must not run")


def _unknown_fields(outcome):
    return (outcome.status, outcome.complete, outcome.alternatives, outcome.detail, outcome.incomplete_reasons)


def _imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module)
    return modules


def test_constants_keep_their_values():
    assert (INVOICE_SEARCH_LIMIT, CREDITS_PER_INVOICE_LIMIT, ALTERNATIVE_LIMIT, NODE_BUDGET) == (64, 8, 2048, 2000000)
    assert (DETAIL_NODE_BUDGET, DETAIL_ALTERNATIVE_LIMIT) == ("node_budget", "alternative_limit")
    assert not hasattr(search_module, "CREDIT_SEARCH_LIMIT")
    assert not hasattr(search_module, "find_valid_alternatives")


def test_the_alternative_limit_covers_every_ledger_the_sandbox_accepts():
    assert ALTERNATIVE_LIMIT >= (2 ** 8 - 1) * 2 ** 3


def test_seventeen_invoices_are_now_searched():
    outcome = search(_proof_set([_invoice("INV_A", "10000.00"), *_filler(16)]))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.complete) == ("unique", True)
    assert _keys(outcome) == [("CUS_1", ["INV_A"], [])]


def test_sixty_four_eligible_invoices_are_searched_completely():
    outcome = search(_proof_set([_invoice("INV_A", "10000.00"), *_filler(63)]))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.complete) == ("unique", True)
    assert _keys(outcome) == [("CUS_1", ["INV_A"], [])]


def test_the_invoice_limit_is_still_per_customer_and_counts_eligible_invoices_only():
    invoices = [
        _invoice("INV_A", "10000.00"),
        *_filler(63),
        *_filler(64, "CUS_2", "INV_G"),
        _invoice("INV_PAID", "7.00", status="paid"),
    ]
    outcome = search(_proof_set(invoices, customers=(ACME, BOREALIS)))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.complete) == ("unique", True)


def test_eight_credits_on_one_invoice_are_searched():
    credits = [_credit(f"CR_{index}", "INV_A", "100.00") for index in range(1, 9)]
    outcome = search(_proof_set([_invoice("INV_A", "10800.00")], credits=credits))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.complete) == ("unique", True)
    assert _keys(outcome) == [("CUS_1", ["INV_A"], [f"CR_{index}" for index in range(1, 9)])]


def test_nine_credits_on_one_invoice_are_unknown_and_never_searched(monkeypatch):
    monkeypatch.setattr("app.services.search.solve", _must_not_run)
    monkeypatch.setattr("app.services.search.build_problem", _must_not_run)
    credits = [_credit(f"CR_{index}", "INV_A", "100.00") for index in range(1, 10)]
    outcome = search(_proof_set([_invoice("INV_A", "10900.00")], credits=credits))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.detail) == ("unknown", "credit_limit")


def test_the_credit_limit_is_per_invoice_and_counts_only_credits_that_can_be_used():
    invoices = [
        _invoice("INV_A", "10000.00"),
        _invoice("INV_B", "500.00"),
        _invoice("INV_PAID", "900.00", status="paid"),
    ]
    credits = [
        *[_credit(f"CR_A{index}", "INV_A", "1.00") for index in range(8)],
        *[_credit(f"CR_B{index}", "INV_B", "1.00") for index in range(8)],
        _credit("CR_INVALID", "INV_A", "1.00", status="invalid"),
        _credit("CR_OTHER", "INV_A", "1.00", customer_id="CUS_2"),
        *[_credit(f"CR_P{index}", "INV_PAID", "1.00") for index in range(9)],
        *[_credit(f"CR_M{index}", "INV_MISSING", "1.00") for index in range(9)],
    ]
    outcome = search(_proof_set(invoices, credits=credits, customers=(ACME, BOREALIS)))
    _assert_well_formed(outcome)
    assert (outcome.status, outcome.complete) == ("unique", True)
    assert _keys(outcome) == [("CUS_1", ["INV_A"], [])]


def test_a_search_that_runs_out_of_budget_is_unknown():
    expected = ("unknown", False, (), "node_budget", ())

    outcome = search(_proof_set(_equal_invoices(40), payment=_payment("2050.00")))
    assert _unknown_fields(outcome) == expected

    customers = [Customer(customer_id=f"C{i:02}", legal_name=f"Supplier {i:02}") for i in range(50)]
    invoices = [
        _invoice(f"INV_{i:02}_{j:02}", "10.00", customer.customer_id)
        for i, customer in enumerate(customers)
        for j in range(16)
    ]
    payment = _payment("85.00")
    dataset = Dataset(payments=[payment], invoices=invoices, customers=customers, credits=[], emails=[])
    proof_set = build_proof_set(payment, dataset)
    assert proof_set.complete is True
    assert proof_set.incomplete_reasons == ()
    assert len(proof_set.proof_bundle.candidate_customers) == 3
    assert len(proof_set.proof_bundle.candidate_invoices) == 800
    assert len({invoice.customer_id for invoice in proof_set.proof_bundle.candidate_invoices}) == 50
    outcome = search(proof_set)
    assert _unknown_fields(outcome) == expected


def test_allocations_found_before_the_budget_ran_out_are_not_reported(monkeypatch):
    invoices = [
        _invoice("INV_A", "700.00"),
        _invoice("INV_B", "500.00"),
        _invoice("INV_C", "300.00"),
        _invoice("INV_D", "200.00"),
    ]
    proof_set = _proof_set(invoices, payment=_payment("1000.00"))

    monkeypatch.setattr("app.services.search.NODE_BUDGET", 14)
    outcome = search(proof_set)
    assert (outcome.status, outcome.alternatives, outcome.detail) == ("unknown", (), "node_budget")

    monkeypatch.setattr("app.services.search.NODE_BUDGET", 15)
    outcome = search(proof_set)
    assert (outcome.status, outcome.complete) == ("ambiguous", True)
    assert _keys(outcome) == [
        ("CUS_1", ["INV_A", "INV_C"], []),
        ("CUS_1", ["INV_B", "INV_C", "INV_D"], []),
    ]


def test_more_allocations_than_the_limit_is_unknown():
    outcome = search(_proof_set(_equal_invoices(16), payment=_payment("800.00")))
    assert (outcome.status, outcome.complete, outcome.alternatives, outcome.detail) == (
        "unknown",
        False,
        (),
        "alternative_limit",
    )


def test_exactly_as_many_allocations_as_the_limit_is_complete(monkeypatch):
    proof_set = _proof_set(
        [_invoice("INV_A", "6000.00"), _invoice("INV_B", "4000.00"), _invoice("INV_C", "10000.00")]
    )

    monkeypatch.setattr("app.services.search.ALTERNATIVE_LIMIT", 2)
    outcome = search(proof_set)
    assert (outcome.status, outcome.complete) == ("ambiguous", True)
    assert len(outcome.alternatives) == 2

    monkeypatch.setattr("app.services.search.ALTERNATIVE_LIMIT", 1)
    outcome = search(proof_set)
    assert (outcome.status, outcome.alternatives, outcome.detail) == ("unknown", (), "alternative_limit")


def test_the_largest_known_sandbox_sized_ledger_is_searched_completely():
    invoices = [_invoice(f"INV_{index}", "2.00") for index in range(7)] + [_invoice("INV_7", "4.00")]
    credits = [_credit(f"CR_{index}", "INV_7", "2.00") for index in range(3)]
    proof_set = _proof_set(invoices, credits=credits, payment=_payment("8.00"))
    outcome = search(proof_set)
    assert (outcome.status, outcome.complete) == ("ambiguous", True)
    assert len(outcome.alternatives) == 266
    assert _json(outcome.alternatives) == _json(find_valid_alternatives(proof_set.proof_bundle))
    assert outcome.alternatives[-1].allocation_id == "ALT_266"


def test_alternatives_are_field_for_field_what_the_enumerator_built():
    invoices = [
        _invoice("INV_A", "12000.00"),
        _invoice("INV_B", "10000.00"),
        _invoice("INV_C", "300.00"),
        _invoice("INV_D", "10000.00", "CUS_2"),
    ]
    credits = [
        _credit("CR_1", "INV_A", "2000.00"),
        _credit("CR_2", "INV_C", "300.00"),
        _credit("CR_3", "INV_C", "300.01"),
    ]
    for amount in ("10000.00", "10000.0", "10000", "1E+4"):
        proof_set = _proof_set(invoices, credits=credits, customers=(ACME, BOREALIS), payment=_payment(amount))
        outcome = search(proof_set)
        assert _json(outcome.alternatives) == _json(find_valid_alternatives(proof_set.proof_bundle))
        assert [alternative.allocation_id for alternative in outcome.alternatives] == [
            f"ALT_{index:03d}" for index in range(1, 6)
        ]
        assert all(str(alternative.calculated_total) == "10000.00" for alternative in outcome.alternatives)
        assert all(isinstance(alternative.invoice_ids, list) for alternative in outcome.alternatives)


def test_an_invalid_payment_amount_is_none_as_before():
    payment = _payment().model_copy(update={"amount": Decimal("NaN")})
    outcome = search(_proof_set([_invoice("INV_A", "10000.00")], payment=payment))
    assert (outcome.status, outcome.complete, outcome.alternatives) == ("none", True, ())


@PROPERTY_SETTINGS
@given(ledgers())
def test_search_returns_exactly_the_enumerators_alternatives_on_generated_ledgers(dataset):
    proof_set = build_proof_set(dataset.payments[0], dataset)
    outcome = search(proof_set)
    assert outcome.complete is True
    assert _json(outcome.alternatives) == _json(find_valid_alternatives(proof_set.proof_bundle))


def test_legacy_corpus_alternatives_are_identical_as_json_and_far_below_every_limit():
    dataset = load_dataset(REPO_ROOT / "data")
    statuses = Counter()
    largest = 0
    for payment in dataset.payments:
        proof_set = build_proof_set(payment, dataset)
        outcome = search(proof_set)
        _assert_well_formed(outcome)
        assert outcome.detail is None
        assert _json(outcome.alternatives) == _json(find_valid_alternatives(proof_set.proof_bundle)), payment.payment_id
        statuses[outcome.status] += 1
        largest = max(largest, len(outcome.alternatives))
    assert statuses == {"unique": 54, "ambiguous": 20, "none": 6}
    assert largest == 3


def test_seventeen_invoices_are_now_matched_by_the_rules_only_path():
    invoices = [_pipeline_invoice("INV_A", "10000.00")] + [
        _pipeline_invoice(f"INV_F{index:02d}", "7.00") for index in range(16)
    ]
    result = process_payment("PAY_1", _dataset(invoices), MustNotBeCalled())
    assert result.decision.decision == "matched_normally"
    assert result.decision.invoice_ids == ["INV_A"]
    assert len(result.candidates["invoices"]) == 17


def test_a_search_out_of_budget_goes_to_review_without_a_model_call():
    invoices = [_pipeline_invoice(f"INV_{index:02d}", "300.00") for index in range(40)]
    result = process_payment("PAY_1", _dataset(invoices), MustNotBeCalled())
    decision = result.decision
    assert (decision.decision, decision.reason) == ("human_review", "search_incomplete")
    assert decision.proof == {
        "search_status": "unknown",
        "search_detail": "node_budget",
        "incomplete_reasons": [],
        "investigator_skipped": True,
    }
    assert (result.baseline.status, result.baseline.reason) == ("unresolved", "search_incomplete")
    assert result.proposal is None
    assert result.proof is None
    assert result.sufficiency is None


def test_more_allocations_than_the_limit_goes_to_review_without_a_model_call():
    invoices = [_pipeline_invoice(f"INV_{index:02d}", "1250.00") for index in range(16)]
    result = process_payment("PAY_1", _dataset(invoices), MustNotBeCalled())
    decision = result.decision
    assert (decision.decision, decision.reason) == ("human_review", "search_incomplete")
    assert decision.proof["search_detail"] == "alternative_limit"


def test_import_boundaries_of_the_search_and_the_solver():
    assert _imported_modules(APP_ROOT / "services" / "search.py") == {
        "collections",
        "dataclasses",
        "typing",
        "app.models",
        "app.services.alternative_finder",
        "app.services.proof_set",
        "app.solver.branch_and_bound",
        "app.solver.minor_units",
        "app.solver.problem",
    }
    solver_root = APP_ROOT / "solver"
    importers = set()
    for path in sorted(APP_ROOT.rglob("*.py")):
        modules = _imported_modules(path)
        assert not any(module == "ortools" or module.startswith("ortools.") for module in modules), path
        if solver_root in path.parents:
            continue
        if any(module == "app.solver" or module.startswith("app.solver.") for module in modules):
            importers.add(path.relative_to(APP_ROOT).as_posix())
    assert importers == {"services/search.py"}
