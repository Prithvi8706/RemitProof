import decimal
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import CandidateBundle, Credit, Customer, Invoice, Payment
from app.services.proof_set import build_proof_set
from app.solver.minor_units import MINOR_UNIT_PLACES, from_minor_units, to_minor_units
from app.solver.problem import Group, Item, Option, Problem, build_problem
from app.utils.loaders import load_dataset
from app.utils.money import money


REPO_ROOT = Path(__file__).resolve().parents[2]
SOLVER_ROOT = REPO_ROOT / "backend" / "app" / "solver"
ACME = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
BOREALIS = Customer(customer_id="CUS_2", legal_name="Borealis Supply Ltd")
FORBIDDEN = ("float", "remitbench", "ground_truth", "verifier_only", "ai_investigator", "import random", "import time")


def _invoice(invoice_id, amount, customer_id="CUS_1", **overrides):
    fields = {
        "invoice_id": invoice_id,
        "customer_id": customer_id,
        "amount": Decimal(amount),
        "currency": "USD",
        "issue_date": date(2026, 6, 16),
        "due_date": date(2026, 7, 16),
        "description": "Services",
    }
    fields.update(overrides)
    return Invoice(**fields)


def _credit(credit_id, invoice_id, amount, customer_id="CUS_1", **overrides):
    fields = {
        "credit_id": credit_id,
        "customer_id": customer_id,
        "invoice_id": invoice_id,
        "amount": Decimal(amount),
        "currency": "USD",
        "reason": "x",
    }
    fields.update(overrides)
    return Credit(**fields)


def _payment(amount="10000.00"):
    return Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=Decimal(amount),
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
    )


def _bundle(invoices, credits=(), payment=None):
    return CandidateBundle(
        payment=payment if payment is not None else _payment(),
        candidate_customers=[ACME, BOREALIS],
        candidate_invoices=list(invoices),
        candidate_credits=list(credits),
    )


def _shape(problem):
    return [
        (
            group.customer_id,
            [
                (item.invoice_id, item.amount, [(option.net, option.credit_ids) for option in item.options])
                for item in group.items
            ],
        )
        for group in problem.groups
    ]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("0.01", 1),
        ("10000.00", 1000000),
        ("9999.99", 999999),
        ("7", 700),
        ("7.5", 750),
        ("10.000", 1000),
        ("1E+3", 100000),
        ("0.00", 0),
        ("-2.50", -250),
    ],
)
def test_to_minor_units_is_exact(text, expected):
    assert MINOR_UNIT_PLACES == 2
    result = to_minor_units(Decimal(text))
    assert result == expected
    assert type(result) is int


@pytest.mark.parametrize("text", ["0.001", "10.005", "1E-3", "0.019"])
def test_to_minor_units_rejects_a_fraction_of_a_minor_unit(text):
    with pytest.raises(ValueError, match="is not a whole number of minor units"):
        to_minor_units(Decimal(text))


@pytest.mark.parametrize("value", [10, 10.0, "10.00", True, None])
def test_to_minor_units_rejects_anything_but_a_decimal(value):
    with pytest.raises(TypeError, match="amount must be a Decimal"):
        to_minor_units(value)


@pytest.mark.parametrize("text", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_to_minor_units_rejects_non_finite_amounts(text):
    with pytest.raises(ValueError, match="amount must be finite"):
        to_minor_units(Decimal(text))


def test_from_minor_units_always_has_two_places():
    results = [str(from_minor_units(value)) for value in (1000000, 5, 0, -250, 70)]
    assert results == ["10000.00", "0.05", "0.00", "-2.50", "0.70"]
    for value in (True, 1.0, "1", None):
        with pytest.raises(TypeError, match="minor must be an int"):
            from_minor_units(value)


def test_conversion_does_not_depend_on_the_decimal_context():
    amount = Decimal("123456789012345678901234567890.12")
    with decimal.localcontext() as context:
        context.prec = 5
        minor = to_minor_units(amount)
        assert minor == 12345678901234567890123456789012
        back = from_minor_units(minor)
        assert back == amount
        assert str(back) == "123456789012345678901234567890.12"


def test_every_legacy_amount_converts_and_returns_unchanged():
    dataset = load_dataset(REPO_ROOT / "data")
    amounts = [record.amount for record in [*dataset.payments, *dataset.invoices, *dataset.credits]]
    for amount in amounts:
        back = from_minor_units(to_minor_units(amount))
        assert back == amount
        assert str(back) == str(money(amount))
    assert len(amounts) == 230


def test_one_invoice_without_credits_has_one_option():
    problem = build_problem(_bundle([_invoice("INV_A", "10000.00")]), 8)
    expected = Problem(
        target=1000000,
        groups=(
            Group(
                customer_id="CUS_1",
                items=(Item(invoice_id="INV_A", amount=1000000, options=(Option(net=1000000, credit_ids=()),)),),
            ),
        ),
    )
    assert problem == expected


def test_groups_are_ordered_by_customer_and_items_by_amount_then_id():
    invoices = [
        _invoice("INV_C", "300.00"),
        _invoice("INV_A", "300.00"),
        _invoice("INV_B", "900.00"),
        _invoice("INV_Z", "50.00", customer_id="CUS_2"),
        _invoice("INV_Y", "70.00", customer_id="CUS_2"),
    ]
    problem = build_problem(_bundle(list(reversed(invoices))), 8)
    assert [(group.customer_id, [item.invoice_id for item in group.items]) for group in problem.groups] == [
        ("CUS_1", ["INV_B", "INV_A", "INV_C"]),
        ("CUS_2", ["INV_Y", "INV_Z"]),
    ]


def test_credit_options_are_every_subset_that_fits_the_invoice():
    credits = [
        _credit("CR_3", "INV_A", "800.00"),
        _credit("CR_1", "INV_A", "300.00"),
        _credit("CR_2", "INV_A", "700.00"),
    ]
    problem = build_problem(_bundle([_invoice("INV_A", "1000.00")], credits), 8)
    assert _shape(problem) == [
        (
            "CUS_1",
            [
                (
                    "INV_A",
                    100000,
                    [
                        (100000, ()),
                        (70000, ("CR_1",)),
                        (0, ("CR_1", "CR_2")),
                        (30000, ("CR_2",)),
                        (20000, ("CR_3",)),
                    ],
                )
            ],
        )
    ]


def test_a_credit_larger_than_its_invoice_gives_no_option():
    credits = [_credit("CR_1", "INV_A", "1000.01"), _credit("CR_2", "INV_A", "1000.00")]
    problem = build_problem(_bundle([_invoice("INV_A", "1000.00")], credits), 8)
    assert _shape(problem)[0][1][0][2] == [(100000, ()), (0, ("CR_2",))]


def test_a_credit_counts_only_for_its_own_customer_and_its_own_eligible_invoice():
    invoices = [
        _invoice("INV_A", "1000.00"),
        _invoice("INV_B", "500.00", customer_id="CUS_2"),
        _invoice("INV_PAID", "400.00", status="paid"),
    ]
    credits = [
        _credit("CR_OK", "INV_A", "100.00"),
        _credit("CR_OTHER_CUSTOMER", "INV_A", "100.00", customer_id="CUS_2"),
        _credit("CR_ON_PAID", "INV_PAID", "100.00"),
        _credit("CR_NO_INVOICE", "INV_MISSING", "100.00"),
        _credit("CR_INVALID", "INV_A", "100.00", status="invalid"),
        _credit("CR_USED", "INV_A", "100.00", consumed_by_payment_id="PAY_0"),
        _credit("CR_EUR", "INV_A", "100.00", currency="EUR"),
    ]
    problem = build_problem(_bundle(invoices, credits), 8)
    assert _shape(problem) == [
        ("CUS_1", [("INV_A", 100000, [(100000, ()), (90000, ("CR_OK",))])]),
        ("CUS_2", [("INV_B", 50000, [(50000, ())])]),
    ]


def test_only_eligible_invoices_become_items():
    invoices = [
        _invoice("INV_OK", "10000.00"),
        _invoice("INV_PAID", "10000.00", status="paid"),
        _invoice("INV_ALLOCATED", "10000.00", allocated_payment_id="PAY_0"),
        _invoice("INV_EUR", "10000.00", currency="EUR"),
        _invoice("INV_FUTURE", "10000.00", issue_date=date(2026, 8, 11)),
    ]
    problem = build_problem(_bundle(invoices), 8)
    assert [[item.invoice_id for item in group.items] for group in problem.groups] == [["INV_OK"]]


def test_no_eligible_invoice_gives_no_group():
    problem = build_problem(_bundle([_invoice("INV_PAID", "10000.00", status="paid")]), 8)
    assert problem == Problem(target=1000000, groups=())


def test_an_invalid_payment_amount_gives_the_empty_problem():
    for amount in (Decimal("NaN"), Decimal("10.001")):
        payment = _payment().model_copy(update={"amount": amount})
        problem = build_problem(_bundle([_invoice("INV_A", "10000.00")], payment=payment), 8)
        assert problem == Problem(target=0, groups=())


def test_more_credits_on_one_invoice_than_the_limit_is_an_error():
    credits = [_credit(f"CR_{index}", "INV_A", "1.00") for index in range(4)]
    bundle = _bundle([_invoice("INV_A", "1000.00")], credits)
    assert len(build_problem(bundle, 4).groups[0].items[0].options) == 16
    with pytest.raises(ValueError, match="^invoice INV_A has 4 eligible credits; the limit is 3$"):
        build_problem(bundle, 3)


def test_the_credit_limit_is_per_invoice_not_per_customer():
    credits = [_credit(f"CR_A{index}", "INV_A", "1.00") for index in range(3)]
    credits += [_credit(f"CR_B{index}", "INV_B", "1.00") for index in range(3)]
    bundle = _bundle([_invoice("INV_A", "1000.00"), _invoice("INV_B", "900.00")], credits)
    problem = build_problem(bundle, 3)
    assert [len(item.options) for item in problem.groups[0].items] == [8, 8]


def test_ineligible_credits_do_not_count_toward_the_limit():
    credits = [_credit(f"CR_{index}", "INV_A", "1.00") for index in range(3)]
    credits.append(_credit("CR_INVALID", "INV_A", "1.00", status="invalid"))
    problem = build_problem(_bundle([_invoice("INV_A", "1000.00")], credits), 3)
    assert len(problem.groups[0].items[0].options) == 8


def test_the_bundle_guarantees_the_unique_identifiers_the_builder_relies_on():
    with pytest.raises(ValueError, match="candidate invoice identifiers must be unique"):
        _bundle([_invoice("INV_A", "10.00"), _invoice("INV_A", "20.00")])
    with pytest.raises(ValueError, match="candidate credit identifiers must be unique"):
        _bundle(
            [_invoice("INV_A", "10.00")],
            [_credit("CR_1", "INV_A", "1.00"), _credit("CR_1", "INV_A", "2.00")],
        )


def test_legacy_corpus_problem_sizes_are_pinned():
    dataset = load_dataset(REPO_ROOT / "data")
    groups = items = options = largest_group = most_options = 0
    assert len(dataset.payments) == 80
    for payment in dataset.payments:
        problem = build_problem(build_proof_set(payment, dataset).proof_bundle, 8)
        assert problem.target == to_minor_units(payment.amount)
        groups += len(problem.groups)
        for group in problem.groups:
            largest_group = max(largest_group, len(group.items))
            for item in group.items:
                items += 1
                options += len(item.options)
                most_options = max(most_options, len(item.options))
                assert item.options[0] == Option(net=item.amount, credit_ids=())
                for option in item.options:
                    assert 0 <= option.net <= item.amount
    assert (groups, items, options, largest_group, most_options) == (648, 799, 944, 4, 4)


def test_solver_package_boundaries():
    paths = sorted(SOLVER_ROOT.rglob("*.py"))
    assert paths
    for path in paths:
        source = path.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN:
            assert forbidden not in source, f"{path.name} contains {forbidden}"
