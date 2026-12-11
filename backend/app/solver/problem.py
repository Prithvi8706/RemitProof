"""One payment's allocation search restated in integers.

One group per customer, one item per eligible invoice, one option per set of that
invoice's eligible credits whose total is at most the invoice amount. Eligibility
comes from the enumerator's own functions and is not restated here.
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple

from app.models import CandidateBundle, Credit
from app.models.payment import is_valid_monetary_amount
from app.services.alternative_finder import eligible_credits, eligible_invoices
from app.solver.minor_units import to_minor_units


@dataclass(frozen=True)
class Option:
    net: int
    credit_ids: Tuple[str, ...]


@dataclass(frozen=True)
class Item:
    invoice_id: str
    amount: int
    options: Tuple[Option, ...]


@dataclass(frozen=True)
class Group:
    customer_id: str
    items: Tuple[Item, ...]


@dataclass(frozen=True)
class Problem:
    target: int
    groups: Tuple[Group, ...]


def _options(amount: int, credits: List[Tuple[str, int]]) -> Tuple[Option, ...]:
    found: List[Option] = []

    def extend(index: int, total: int, chosen: Tuple[str, ...]) -> None:
        if index == len(credits):
            found.append(Option(net=amount - total, credit_ids=chosen))
            return
        credit_id, value = credits[index]
        if total + value <= amount:
            extend(index + 1, total + value, chosen + (credit_id,))
        extend(index + 1, total, chosen)

    extend(0, 0, ())
    return tuple(sorted(found, key=lambda option: option.credit_ids))


def build_problem(bundle: CandidateBundle, credit_limit: int) -> Problem:
    if not is_valid_monetary_amount(bundle.payment.amount):
        return Problem(target=0, groups=())
    invoices = eligible_invoices(bundle)
    credits = eligible_credits(bundle)

    items_by_customer: Dict[str, List[Item]] = {}
    for invoice in invoices:
        linked: List[Credit] = sorted(
            (
                credit
                for credit in credits
                if credit.customer_id == invoice.customer_id and credit.invoice_id == invoice.invoice_id
            ),
            key=lambda credit: credit.credit_id,
        )
        if len(linked) > credit_limit:
            raise ValueError(
                f"invoice {invoice.invoice_id} has {len(linked)} eligible credits; the limit is {credit_limit}"
            )
        amount = to_minor_units(invoice.amount)
        options = _options(amount, [(credit.credit_id, to_minor_units(credit.amount)) for credit in linked])
        item = Item(invoice_id=invoice.invoice_id, amount=amount, options=options)
        items_by_customer.setdefault(invoice.customer_id, []).append(item)

    groups = tuple(
        Group(
            customer_id=customer_id,
            items=tuple(sorted(items_by_customer[customer_id], key=lambda item: (-item.amount, item.invoice_id))),
        )
        for customer_id in sorted(items_by_customer)
    )
    return Problem(target=to_minor_units(bundle.payment.amount), groups=groups)
