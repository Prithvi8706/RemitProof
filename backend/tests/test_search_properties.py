from datetime import date
from decimal import Decimal
from typing import FrozenSet, List, Set, Tuple

from hypothesis import HealthCheck, find, given, settings
from hypothesis import strategies as st

from app.models import Credit, Customer, Invoice, Payment
from app.services.alternative_finder import find_valid_alternatives
from app.services.proof_set import build_proof_set
from app.services.search import search
from app.utils.loaders import Dataset


PAYMENT_DATE = date(2026, 8, 10)
PROPERTY_SETTINGS = settings(
    max_examples=300,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
CUSTOMERS = [
    Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd"),
    Customer(customer_id="CUS_2", legal_name="Borealis Supply Ltd"),
]
INVOICE_AMOUNTS = (
    Decimal("100.00"),
    Decimal("200.00"),
    Decimal("300.00"),
    Decimal("400.00"),
    Decimal("500.00"),
    Decimal("700.00"),
    Decimal("1000.00"),
)
CREDIT_AMOUNTS = (
    Decimal("50.00"),
    Decimal("100.00"),
    Decimal("200.00"),
    Decimal("300.00"),
)
Key = Tuple[str, FrozenSet[str], FrozenSet[str]]


def oracle(payment: Payment, invoices: List[Invoice], credits: List[Credit]) -> Set[Key]:
    payment_cents = int(payment.amount * 100)
    result = set()
    for customer_id in sorted({invoice.customer_id for invoice in invoices}):
        open_invoices = [
            invoice
            for invoice in invoices
            if invoice.customer_id == customer_id
            and invoice.status == "open"
            and invoice.allocated_payment_id is None
            and invoice.currency == payment.currency
            and invoice.issue_date <= payment.date
        ]
        usable_credits = [
            credit
            for credit in credits
            if credit.customer_id == customer_id
            and credit.status == "valid"
            and credit.consumed_by_payment_id is None
            and credit.currency == payment.currency
        ]
        for invoice_mask in range(1, 2 ** len(open_invoices)):
            chosen_invoices = [
                invoice for index, invoice in enumerate(open_invoices) if invoice_mask & (1 << index)
            ]
            chosen_invoice_ids = {invoice.invoice_id for invoice in chosen_invoices}
            for credit_mask in range(2 ** len(usable_credits)):
                chosen_credits = [
                    credit for index, credit in enumerate(usable_credits) if credit_mask & (1 << index)
                ]
                if any(credit.invoice_id not in chosen_invoice_ids for credit in chosen_credits):
                    continue
                over_limit = False
                for invoice in chosen_invoices:
                    linked_cents = 0
                    for credit in chosen_credits:
                        if credit.invoice_id == invoice.invoice_id:
                            linked_cents += int(credit.amount * 100)
                    if linked_cents > int(invoice.amount * 100):
                        over_limit = True
                if over_limit:
                    continue
                invoice_cents = 0
                for invoice in chosen_invoices:
                    invoice_cents += int(invoice.amount * 100)
                credit_cents = 0
                for credit in chosen_credits:
                    credit_cents += int(credit.amount * 100)
                if invoice_cents - credit_cents != payment_cents:
                    continue
                result.add(
                    (
                        customer_id,
                        frozenset(chosen_invoice_ids),
                        frozenset(credit.credit_id for credit in chosen_credits),
                    )
                )
    return result


def _keys(alternatives) -> Set[Key]:
    return {
        (alternative.customer_id, frozenset(alternative.invoice_ids), frozenset(alternative.credit_ids))
        for alternative in alternatives
    }


@st.composite
def ledgers(draw) -> Dataset:
    invoices = []
    credits = []
    invoices_by_customer = {}
    credits_by_customer = {}
    for customer, maximum in ((CUSTOMERS[0], 10), (CUSTOMERS[1], 4)):
        suffix = customer.customer_id[-1]
        customer_invoices = []
        count = draw(st.integers(min_value=0, max_value=maximum))
        for index in range(count):
            customer_invoices.append(
                Invoice(
                    invoice_id=f"INV_{suffix}{index}",
                    customer_id=customer.customer_id,
                    amount=draw(st.sampled_from(INVOICE_AMOUNTS)),
                    currency=draw(st.sampled_from(["USD", "USD", "USD", "USD", "EUR"])),
                    issue_date=draw(st.sampled_from([date(2026, 6, 16)] * 3 + [date(2026, 9, 1)])),
                    due_date=date(2026, 7, 16),
                    description="Services",
                    status=draw(st.sampled_from(["open", "open", "open", "open", "paid"])),
                )
            )
        customer_credits = []
        if customer_invoices:
            credit_count = draw(st.integers(min_value=0, max_value=3))
            for index in range(credit_count):
                customer_credits.append(
                    Credit(
                        credit_id=f"CR_{suffix}{index}",
                        customer_id=customer.customer_id,
                        invoice_id=draw(st.sampled_from(customer_invoices)).invoice_id,
                        amount=draw(st.sampled_from(CREDIT_AMOUNTS)),
                        currency="USD",
                        reason="Rebate",
                        status=draw(st.sampled_from(["valid", "valid", "valid", "invalid"])),
                    )
                )
        invoices_by_customer[customer.customer_id] = customer_invoices
        credits_by_customer[customer.customer_id] = customer_credits
        invoices.extend(customer_invoices)
        credits.extend(customer_credits)

    amount = Decimal(draw(st.sampled_from(["500.00", "1000.00", "1500.00", "2100.00"])))

    first_invoices = invoices_by_customer["CUS_1"]
    if first_invoices and draw(st.booleans()):
        drawn_invoices = draw(
            st.lists(
                st.sampled_from(first_invoices),
                min_size=1,
                max_size=4,
                unique_by=lambda invoice: invoice.invoice_id,
            )
        )
        drawn_invoice_ids = {invoice.invoice_id for invoice in drawn_invoices}
        linked_credits = [
            credit for credit in credits_by_customer["CUS_1"] if credit.invoice_id in drawn_invoice_ids
        ]
        if linked_credits:
            drawn_credits = draw(
                st.lists(
                    st.sampled_from(linked_credits),
                    min_size=0,
                    max_size=3,
                    unique_by=lambda credit: credit.credit_id,
                )
            )
        else:
            drawn_credits = []
        net = sum((invoice.amount for invoice in drawn_invoices), Decimal("0")) - sum(
            (credit.amount for credit in drawn_credits), Decimal("0")
        )
        if net > 0:
            amount = net

    first_invoice_id = invoices[0].invoice_id if invoices else ""
    remittance_reference = draw(st.sampled_from(["", "", first_invoice_id]))

    payment = Payment(
        payment_id="PAY_1",
        date=PAYMENT_DATE,
        amount=amount,
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
        remittance_reference=remittance_reference,
    )
    return Dataset(
        payments=[payment],
        invoices=invoices,
        customers=list(CUSTOMERS),
        credits=credits,
        emails=[],
    )


def _outcome(dataset):
    proof_set = build_proof_set(dataset.payments[0], dataset)
    return proof_set, search(proof_set)


def _hand_invoice(invoice_id: str, amount: str, **overrides: object) -> Invoice:
    fields = {
        "invoice_id": invoice_id,
        "customer_id": "CUS_1",
        "amount": Decimal(amount),
        "currency": "USD",
        "issue_date": date(2026, 6, 16),
        "due_date": date(2026, 7, 16),
        "description": "Services",
    }
    fields.update(overrides)
    return Invoice(**fields)


def _hand_credit(credit_id: str, invoice_id: str, amount: str, **overrides: object) -> Credit:
    fields = {
        "credit_id": credit_id,
        "customer_id": "CUS_1",
        "invoice_id": invoice_id,
        "amount": Decimal(amount),
        "currency": "USD",
        "reason": "Rebate",
    }
    fields.update(overrides)
    return Credit(**fields)


def test_the_oracle_agrees_with_three_ledgers_worked_by_hand():
    payment = Payment(
        payment_id="PAY_1",
        date=PAYMENT_DATE,
        amount=Decimal("500.00"),
        currency="USD",
        payer_name="Acme Trading Ltd",
    )

    assert oracle(
        payment,
        [_hand_invoice("INV_A", "500.00"), _hand_invoice("INV_B", "300.00")],
        [],
    ) == {("CUS_1", frozenset({"INV_A"}), frozenset())}

    assert oracle(
        payment,
        [
            _hand_invoice("INV_A", "500.00"),
            _hand_invoice("INV_B", "300.00"),
            _hand_invoice("INV_C", "200.00"),
        ],
        [],
    ) == {
        ("CUS_1", frozenset({"INV_A"}), frozenset()),
        ("CUS_1", frozenset({"INV_B", "INV_C"}), frozenset()),
    }

    assert oracle(
        payment,
        [
            _hand_invoice("INV_A", "600.00"),
            _hand_invoice("INV_B", "500.00", status="paid"),
            _hand_invoice("INV_C", "500.00", currency="EUR"),
        ],
        [
            _hand_credit("CR_1", "INV_A", "100.00"),
            _hand_credit("CR_2", "INV_A", "100.00", status="invalid"),
        ],
    ) == {("CUS_1", frozenset({"INV_A"}), frozenset({"CR_1"}))}

    assert (
        oracle(
            payment,
            [
                _hand_invoice("INV_A", "400.00"),
                _hand_invoice("INV_B", "500.00", issue_date=date(2026, 9, 1)),
            ],
            [],
        )
        == set()
    )


def test_the_generator_reaches_every_search_status():
    quick = settings(max_examples=2000, derandomize=True, database=None, deadline=None)
    for status in ("unique", "ambiguous", "none"):
        find(ledgers(), lambda dataset: _outcome(dataset)[1].status == status, settings=quick)


@PROPERTY_SETTINGS
@given(ledgers())
def test_search_equals_the_oracle_over_the_proof_bundle(dataset):
    proof_set, outcome = _outcome(dataset)
    assert outcome.status != "unknown"
    proof_bundle = proof_set.proof_bundle
    expected = oracle(
        dataset.payments[0], proof_bundle.candidate_invoices, proof_bundle.candidate_credits
    )
    assert _keys(outcome.alternatives) == expected
    assert len(outcome.alternatives) == len(expected)
    if len(expected) == 0:
        assert outcome.status == "none"
    elif len(expected) == 1:
        assert outcome.status == "unique"
    else:
        assert outcome.status == "ambiguous"


@PROPERTY_SETTINGS
@given(ledgers())
def test_search_covers_the_whole_ledger_of_every_candidate_customer(dataset):
    proof_set, outcome = _outcome(dataset)
    over_the_ledger = oracle(dataset.payments[0], dataset.invoices, dataset.credits)
    candidate_customer_ids = {
        customer.customer_id for customer in proof_set.proof_bundle.candidate_customers
    }
    required = {key for key in over_the_ledger if key[0] in candidate_customer_ids}
    assert required <= _keys(outcome.alternatives)
    assert _keys(outcome.alternatives) <= over_the_ledger


@PROPERTY_SETTINGS
@given(ledgers())
def test_the_prompt_view_never_has_an_allocation_the_search_lacks(dataset):
    proof_set, outcome = _outcome(dataset)
    assert _keys(find_valid_alternatives(proof_set.prompt_bundle)) <= _keys(outcome.alternatives)


@PROPERTY_SETTINGS
@given(ledgers(), st.randoms(use_true_random=False))
def test_search_does_not_depend_on_record_order(dataset, random):
    _, outcome = _outcome(dataset)
    invoices = list(dataset.invoices)
    credits = list(dataset.credits)
    customers = list(dataset.customers)
    random.shuffle(invoices)
    random.shuffle(credits)
    random.shuffle(customers)
    shuffled = Dataset(
        payments=[dataset.payments[0]],
        invoices=invoices,
        customers=customers,
        credits=credits,
        emails=[],
    )
    _, again = _outcome(shuffled)
    assert again.status == outcome.status
    assert [a.model_dump() for a in again.alternatives] == [a.model_dump() for a in outcome.alternatives]
