from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import List, Optional

from hypothesis import strategies as st

from app.models import (
    AlternativeAllocation,
    Credit,
    Customer,
    InvestigationProposal,
    Invoice,
    Payment,
    RemittanceEmail,
)
from app.services.authorization import authorizable_allocations, canonical_proposal
from app.services.proof_set import build_proof_set
from app.services.search import search
from app.utils.loaders import Dataset
from tests.test_search_properties import ledgers


EMAIL_DATE = date(2026, 8, 9)
SENDERS = {"CUS_1": "ap@acmetrading.example", "CUS_2": "ap@borealissupply.example"}
INSTRUCTION = "Apply BNK-1 only to {ids}."
CREDIT_INSTRUCTION = " Apply credit {credit} against {invoice}."
INVOICE_SENTENCES = (
    "Apply BNK-1 only to {ids}.",
    "Please allocate this payment to {ids}.",
    "Do not apply this payment to {ids}.",
    "{ids} was already paid.",
    "This transfer settles {ids} in full.",
)
CREDIT_SENTENCES = ("Apply credit {credit} against {invoice}.", "Do not use {credit}.")
PLAIN_SENTENCE = "Thank you for your business."
EMAIL_MODES = ("none", "instruction", "instruction", "instruction_per_customer", "sentences", "sentences")
PROPOSAL_KINDS = ("authorizable", "canonical", "arbitrary", "unavailable")
CASE_SHAPES = ("any", "solvable", "solvable", "solvable", "conflict")
INERT_CURRENCY = "XTS"
INERT_NAMES = ("Qorvash Vendt", "Zelmira Okk", "Praxil Dunmore")
INERT_SENTENCES = (
    "Statement for {invoice} is attached.",
    "Apply this payment only to {invoice}.",
    "Do not apply this payment to {invoice}.",
    "We sent {currency} {amount} last week.",
    "Apply credit {credit} against {invoice}.",
)


@dataclass(frozen=True)
class Case:
    dataset: Dataset
    proposal: Optional[InvestigationProposal]


def join_ids(ids: List[str]) -> str:
    if len(ids) <= 1:
        return "".join(ids)
    return ", ".join(ids[:-1]) + " and " + ids[-1]


def alternatives_of(dataset: Dataset) -> List[AlternativeAllocation]:
    return list(search(build_proof_set(dataset.payments[0], dataset)).alternatives)


def instruction_email(dataset: Dataset, alternative: AlternativeAllocation, number: int) -> RemittanceEmail:
    linked_invoice = {credit.credit_id: credit.invoice_id for credit in dataset.credits}
    body = INSTRUCTION.format(ids=join_ids(sorted(alternative.invoice_ids)))
    for credit_id in sorted(alternative.credit_ids):
        body += CREDIT_INSTRUCTION.format(credit=credit_id, invoice=linked_invoice[credit_id])
    return RemittanceEmail(
        email_id=f"EMAIL_{number}",
        sender=SENDERS[alternative.customer_id],
        customer_id=alternative.customer_id,
        date=EMAIL_DATE,
        subject="Remittance BNK-1",
        body=body,
    )


@st.composite
def sentence_emails(draw, dataset: Dataset, number: int) -> RemittanceEmail:
    customer_id = draw(st.sampled_from(["CUS_1", "CUS_1", "CUS_2"]))
    own_invoices = sorted(
        invoice.invoice_id for invoice in dataset.invoices if invoice.customer_id == customer_id
    )
    own_credits = sorted(
        (credit.credit_id, credit.invoice_id)
        for credit in dataset.credits
        if credit.customer_id == customer_id
    )
    sentences = []
    count = draw(st.integers(min_value=1, max_value=2))
    for _ in range(count):
        kind = draw(st.sampled_from(["invoice", "invoice", "invoice", "credit", "plain"]))
        if kind == "invoice" and own_invoices:
            chosen = draw(
                st.lists(
                    st.sampled_from(own_invoices),
                    min_size=1,
                    max_size=min(3, len(own_invoices)),
                    unique=True,
                )
            )
            template = draw(st.sampled_from(INVOICE_SENTENCES))
            sentences.append(template.format(ids=join_ids(sorted(chosen))))
        elif kind == "credit" and own_credits:
            credit_id, invoice_id = draw(st.sampled_from(own_credits))
            template = draw(st.sampled_from(CREDIT_SENTENCES))
            sentences.append(template.format(credit=credit_id, invoice=invoice_id))
        else:
            sentences.append(PLAIN_SENTENCE)
    return RemittanceEmail(
        email_id=f"EMAIL_{number}",
        sender=SENDERS[customer_id],
        customer_id=customer_id,
        date=EMAIL_DATE,
        subject="Remittance BNK-1",
        body=" ".join(sentences),
    )


@st.composite
def emails_for(draw, dataset: Dataset, mode: Optional[str] = None) -> List[RemittanceEmail]:
    alternatives = alternatives_of(dataset)
    if mode is None:
        mode = draw(st.sampled_from(EMAIL_MODES))
    if mode == "none":
        return []
    if mode == "instruction" and alternatives:
        index = draw(st.integers(min_value=0, max_value=len(alternatives) - 1))
        emails = [instruction_email(dataset, alternatives[index], 1)]
        if draw(st.booleans()):
            emails.append(draw(sentence_emails(dataset, 2)))
        return emails
    if mode == "instruction_per_customer":
        emails = []
        for customer_id in ("CUS_1", "CUS_2"):
            own = [alternative for alternative in alternatives if alternative.customer_id == customer_id]
            if own:
                index = draw(st.integers(min_value=0, max_value=len(own) - 1))
                emails.append(instruction_email(dataset, own[index], len(emails) + 1))
        return emails
    count = draw(st.integers(min_value=1, max_value=2))
    return [draw(sentence_emails(dataset, number)) for number in range(1, count + 1)]


@st.composite
def proposals_for(draw, dataset: Dataset) -> Optional[InvestigationProposal]:
    kind = draw(st.sampled_from(PROPOSAL_KINDS))
    if kind == "unavailable":
        return None
    proof_set = build_proof_set(dataset.payments[0], dataset)
    alternatives = search(proof_set).alternatives
    if kind == "authorizable":
        found = authorizable_allocations(proof_set.proof_bundle, alternatives)
        if found:
            return found[0][1]
        return InvestigationProposal(payment_id="PAY_1")
    if kind == "canonical" and alternatives:
        index = draw(st.integers(min_value=0, max_value=len(alternatives) - 1))
        return canonical_proposal(proof_set.proof_bundle, alternatives[index])
    customer_id = draw(st.sampled_from(["CUS_1", "CUS_2"]))
    invoice_pool = sorted(invoice.invoice_id for invoice in dataset.invoices)
    credit_pool = sorted(credit.credit_id for credit in dataset.credits)
    evidence_pool = sorted(
        [customer_id]
        + [email.email_id for email in dataset.emails]
        + [credit.credit_id for credit in dataset.credits]
    )
    if invoice_pool:
        invoice_ids = draw(st.lists(st.sampled_from(invoice_pool), max_size=3, unique=True))
    else:
        invoice_ids = []
    if credit_pool:
        credit_ids = draw(st.lists(st.sampled_from(credit_pool), max_size=2, unique=True))
    else:
        credit_ids = []
    evidence_ids = draw(st.lists(st.sampled_from(evidence_pool), max_size=4, unique=True))
    return InvestigationProposal(
        payment_id="PAY_1",
        proposed_customer=customer_id,
        invoice_ids=invoice_ids,
        credit_ids=credit_ids,
        evidence_ids=evidence_ids,
    )


@st.composite
def cases(draw) -> Case:
    shape = draw(st.sampled_from(CASE_SHAPES))
    if shape == "any":
        ledger = draw(ledgers())
    else:
        ledger = draw(ledgers().filter(lambda candidate: len(alternatives_of(candidate)) > 0))
    invoices = list(ledger.invoices)
    if shape == "conflict":
        payment = ledger.payments[0]
        invoices.append(
            Invoice(
                invoice_id="INV_2X",
                customer_id="CUS_2",
                amount=payment.amount,
                currency="USD",
                issue_date=date(2026, 6, 16),
                due_date=date(2026, 7, 16),
                description="Services",
            )
        )
        shared = True
    else:
        shared = draw(st.booleans())
    customers = list(ledger.customers)
    if shared:
        customers[1] = customers[1].model_copy(update={"known_payers": ["Acme Trading Ltd"]})
    without_emails = Dataset(
        payments=list(ledger.payments),
        invoices=invoices,
        customers=customers,
        credits=list(ledger.credits),
        emails=[],
    )
    mode = "instruction_per_customer" if shape == "conflict" else None
    emails = draw(emails_for(without_emails, mode))
    dataset = Dataset(
        payments=list(ledger.payments),
        invoices=invoices,
        customers=customers,
        credits=list(ledger.credits),
        emails=emails,
    )
    proposal = draw(proposals_for(dataset))
    return Case(dataset, proposal)


@st.composite
def shuffled(draw, dataset: Dataset) -> Dataset:
    payments = draw(st.permutations(dataset.payments))
    invoices = draw(st.permutations(dataset.invoices))
    customers = draw(st.permutations(dataset.customers))
    credits = draw(st.permutations(dataset.credits))
    emails = draw(st.permutations(dataset.emails))
    return Dataset(
        payments=list(payments),
        invoices=list(invoices),
        customers=list(customers),
        credits=list(credits),
        emails=list(emails),
    )


@st.composite
def inert_additions(draw, dataset: Dataset, payment_id: str) -> Dataset:
    payment = dataset.payments_by_id[payment_id]
    added_payments = []
    added_invoices = []
    added_customers = []
    added_credits = []
    added_emails = []
    customer_count = draw(st.integers(min_value=1, max_value=3))
    for number in range(1, customer_count + 1):
        customer_id = f"CUS_Z{number}"
        added_customers.append(Customer(customer_id=customer_id, legal_name=INERT_NAMES[number - 1]))

        own_invoices = []
        invoice_count = draw(st.integers(min_value=0, max_value=3))
        for index in range(invoice_count):
            own_invoices.append(
                Invoice(
                    invoice_id=f"INV_Z{number}{index}",
                    customer_id=customer_id,
                    amount=draw(st.sampled_from([payment.amount, Decimal("100.00"), Decimal("12345.67")])),
                    currency=INERT_CURRENCY,
                    issue_date=draw(st.sampled_from([date(2026, 6, 16), date(2026, 9, 1)])),
                    due_date=date(2026, 7, 16),
                    description="Services",
                    status=draw(st.sampled_from(["open", "paid", "closed"])),
                )
            )

        own_credits = []
        credit_count = draw(st.integers(min_value=0, max_value=2)) if own_invoices else 0
        for index in range(credit_count):
            own_credits.append(
                Credit(
                    credit_id=f"CR_Z{number}{index}",
                    customer_id=customer_id,
                    invoice_id=draw(st.sampled_from(own_invoices)).invoice_id,
                    amount=draw(st.sampled_from([Decimal("50.00"), payment.amount])),
                    currency=draw(st.sampled_from([INERT_CURRENCY, payment.currency])),
                    reason="Rebate",
                    status=draw(st.sampled_from(["valid", "invalid", "consumed"])),
                )
            )

        first_invoice = own_invoices[0].invoice_id if own_invoices else ""
        first_credit = own_credits[0].credit_id if own_credits else ""
        email_count = draw(st.integers(min_value=0, max_value=2))
        for index in range(email_count):
            sentence = draw(st.sampled_from(INERT_SENTENCES))
            if "{credit}" in sentence and not own_credits:
                sentence = INERT_SENTENCES[0]
            if "{invoice}" in sentence and not own_invoices:
                sentence = INERT_SENTENCES[3]
            added_emails.append(
                RemittanceEmail(
                    email_id=f"EMAIL_Z{number}{index}",
                    sender=f"ap@inert{number}.example",
                    customer_id=customer_id,
                    date=draw(st.sampled_from([payment.date, date(2026, 1, 5)])),
                    subject="Monthly statement",
                    body=sentence.format(
                        invoice=first_invoice,
                        credit=first_credit,
                        currency=payment.currency,
                        amount=format(payment.amount, "f"),
                    ),
                )
            )

        if draw(st.booleans()):
            added_payments.append(
                Payment(
                    payment_id=f"PAY_Z{number}",
                    date=payment.date,
                    amount=payment.amount,
                    currency=payment.currency,
                    payer_name=draw(st.sampled_from([payment.payer_name, INERT_NAMES[number - 1]])),
                    bank_reference=f"BNK-Z{number}",
                )
            )

        added_invoices.extend(own_invoices)
        added_credits.extend(own_credits)

    return Dataset(
        payments=list(dataset.payments) + added_payments,
        invoices=list(dataset.invoices) + added_invoices,
        customers=list(dataset.customers) + added_customers,
        credits=list(dataset.credits) + added_credits,
        emails=list(dataset.emails) + added_emails,
    )
