import itertools
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import Credit, Customer, Invoice
from app.services.proof_set import build_proof_set
from app.services.search import search
from remitbench.adapter import to_dataset
from remitbench.oracle import (
    ORACLE_INVOICE_LIMIT,
    OracleLimitExceeded,
    eligible_credits,
    eligible_invoices,
    valid_allocations,
)
from remitbench.schema import load_case


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


def _invoice(invoice_id, customer_id, amount, **changes):
    fields = {
        "invoice_id": invoice_id,
        "customer_id": customer_id,
        "amount": Decimal(amount),
        "currency": "INR",
        "issue_date": date(2026, 8, 1),
        "due_date": date(2026, 9, 1),
        "description": "Goods",
        "status": "open",
    }
    fields.update(changes)
    return Invoice(**fields)


def _naive(case):
    invoices = eligible_invoices(case)
    credits = eligible_credits(case)
    result = set()
    for customer_id in {invoice.customer_id for invoice in invoices}:
        own = [invoice for invoice in invoices if invoice.customer_id == customer_id]
        for size in range(1, len(own) + 1):
            for chosen in itertools.combinations(own, size):
                chosen_ids = {invoice.invoice_id for invoice in chosen}
                linked = [
                    credit
                    for credit in credits
                    if credit.customer_id == customer_id and credit.invoice_id in chosen_ids
                ]
                for credit_size in range(len(linked) + 1):
                    for picked in itertools.combinations(linked, credit_size):
                        net = sum((invoice.amount for invoice in chosen), Decimal("0")) - sum(
                            (credit.amount for credit in picked), Decimal("0")
                        )
                        if net == case.payment.amount:
                            result.add(
                                (
                                    customer_id,
                                    tuple(sorted(chosen_ids)),
                                    tuple(sorted(credit.credit_id for credit in picked)),
                                )
                            )
    return sorted(result)


EXPECTED = {
    "EX01": [
        ("C-HARBOUR", ("HF/26-27/0412", "HF/26-27/0431"), ()),
        ("C-HARBOUR", ("HF/26-27/0440",), ()),
    ],
    "EX02": [
        ("C-NORTHGATE", ("NG-118", "NG-121"), ()),
        ("C-NORTHGATE", ("NG-125",), ()),
    ],
    "EX03": [("C-ELMSWOOD", ("EC-3301",), ("CN-88",))],
}


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_examples_have_the_expected_exact_allocations(name):
    assert valid_allocations(_example(name)) == EXPECTED[name]


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_oracle_agrees_with_the_pipeline_search_on_the_examples(name):
    case = _example(name)
    outcome = search(build_proof_set(case.payment, to_dataset(case)))
    found = sorted(
        (
            alternative.customer_id,
            tuple(sorted(alternative.invoice_ids)),
            tuple(sorted(alternative.credit_ids)),
        )
        for alternative in outcome.alternatives
    )
    assert outcome.complete is True
    assert found == valid_allocations(case)


def test_oracle_agrees_with_a_naive_enumeration_on_generated_ledgers():
    base = _example("EX03")
    non_empty = 0
    for number in range(60):
        rng = random.Random(number)
        customer_ids = ["C-ELMSWOOD", "C-OTHER"][: rng.choice([1, 2])]
        customers = [
            Customer(customer_id=customer_id, legal_name=customer_id) for customer_id in customer_ids
        ]
        invoices = []
        credits = []
        for customer_id in customer_ids:
            for index in range(rng.randint(1, 6)):
                invoice_id = f"{customer_id}-INV-{index}"
                invoices.append(
                    _invoice(invoice_id, customer_id, str(rng.choice([100, 200, 300, 400, 500, 700])))
                )
                if rng.random() < 0.4:
                    credits.append(
                        Credit(
                            credit_id=f"{customer_id}-CR-{index}",
                            customer_id=customer_id,
                            invoice_id=invoice_id,
                            amount=Decimal(str(rng.choice([50, 100, 200]))),
                            currency="INR",
                            reason="Rebate",
                        )
                    )
        payment = base.payment.model_copy(
            update={"amount": Decimal(str(rng.choice([300, 500, 600, 900])))}
        )
        case = base.model_copy(
            update={
                "payment": payment,
                "customers": customers,
                "invoices": invoices,
                "credits": credits,
            }
        )
        expected = _naive(case)
        assert valid_allocations(case) == expected
        if expected:
            non_empty += 1
    assert non_empty >= 30


@pytest.mark.parametrize(
    "record, changes",
    [
        ("invoice", {"status": "paid"}),
        ("invoice", {"allocated_payment_id": "RCPT-OLD"}),
        ("invoice", {"currency": "USD"}),
        ("invoice", {"issue_date": date(2026, 10, 7)}),
        ("credit", {"status": "invalid"}),
        ("credit", {"status": "consumed"}),
        ("credit", {"consumed_by_payment_id": "RCPT-OLD"}),
        ("credit", {"currency": "USD"}),
        ("credit", {"invoice_id": "EC-3302"}),
    ],
)
def test_an_ineligible_record_removes_the_allocation(record, changes):
    case = _example("EX03")
    if record == "invoice":
        invoices = [
            invoice.model_copy(update=changes) if invoice.invoice_id == "EC-3301" else invoice
            for invoice in case.invoices
        ]
        case = case.model_copy(update={"invoices": invoices})
    else:
        credits = [
            credit.model_copy(update=changes) if credit.credit_id == "CN-88" else credit
            for credit in case.credits
        ]
        case = case.model_copy(update={"credits": credits})
    assert valid_allocations(case) == []


def test_an_allocation_never_mixes_customers():
    case = _example("EX02")
    customers = case.customers + [Customer(customer_id="C-OTHER", legal_name="Other Traders")]
    invoices = []
    for invoice in case.invoices:
        if invoice.invoice_id == "NG-121":
            invoices.append(invoice.model_copy(update={"customer_id": "C-OTHER"}))
        elif invoice.invoice_id != "NG-125":
            invoices.append(invoice)
    case = case.model_copy(update={"customers": customers, "invoices": invoices})
    assert valid_allocations(case) == []


def test_invoice_limit():
    case = _example("EX02")
    big = [_invoice(f"BIG-{index:02d}", "C-NORTHGATE", "90000.00") for index in range(25)]
    assert ORACLE_INVOICE_LIMIT == 24
    assert valid_allocations(case.model_copy(update={"invoices": big[:24]})) == []
    with pytest.raises(
        OracleLimitExceeded, match="customer C-NORTHGATE has 25 eligible invoices; the limit is 24"
    ):
        valid_allocations(case.model_copy(update={"invoices": big}))
