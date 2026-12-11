from typing import List, Tuple

from app.models import Credit, Invoice
from remitbench.schema import BenchCase


ORACLE_INVOICE_LIMIT = 24
Allocation = Tuple[str, Tuple[str, ...], Tuple[str, ...]]


class OracleLimitExceeded(ValueError):
    pass


def minor_units(amount) -> int:
    return int(amount * 100)


def eligible_invoices(case: BenchCase) -> List[Invoice]:
    return [
        invoice
        for invoice in case.invoices
        if invoice.status == "open"
        and invoice.allocated_payment_id is None
        and invoice.currency == case.payment.currency
        and invoice.issue_date <= case.payment.date
    ]


def eligible_credits(case: BenchCase) -> List[Credit]:
    return [
        credit
        for credit in case.credits
        if credit.status == "valid"
        and credit.consumed_by_payment_id is None
        and credit.currency == case.payment.currency
    ]


def valid_allocations(case: BenchCase) -> List[Allocation]:
    target = minor_units(case.payment.amount)
    all_invoices = eligible_invoices(case)
    all_credits = eligible_credits(case)
    found = set()
    for customer_id in sorted({invoice.customer_id for invoice in all_invoices}):
        invoices = sorted(
            (invoice for invoice in all_invoices if invoice.customer_id == customer_id),
            key=lambda invoice: invoice.invoice_id,
        )
        if len(invoices) > ORACLE_INVOICE_LIMIT:
            raise OracleLimitExceeded(
                f"customer {customer_id} has {len(invoices)} eligible invoices; "
                f"the limit is {ORACLE_INVOICE_LIMIT}"
            )
        invoice_ids = {invoice.invoice_id for invoice in invoices}
        credits = sorted(
            (
                credit
                for credit in all_credits
                if credit.customer_id == customer_id and credit.invoice_id in invoice_ids
            ),
            key=lambda credit: credit.credit_id,
        )
        credit_total = sum(minor_units(credit.amount) for credit in credits)

        def credit_subsets(usable: List[Credit], position: int, needed: int, picked: List[Credit]):
            if needed == 0:
                yield list(picked)
                return
            for index in range(position, len(usable)):
                amount = minor_units(usable[index].amount)
                if amount <= needed:
                    picked.append(usable[index])
                    yield from credit_subsets(usable, index + 1, needed - amount, picked)
                    picked.pop()

        def walk(index: int, chosen: List[Invoice], total: int) -> None:
            if total - credit_total > target:
                return
            if index == len(invoices):
                if not chosen or total < target:
                    return
                chosen_ids = {invoice.invoice_id for invoice in chosen}
                usable = [credit for credit in credits if credit.invoice_id in chosen_ids]
                for subset in credit_subsets(usable, 0, total - target, []):
                    found.add(
                        (
                            customer_id,
                            tuple(sorted(chosen_ids)),
                            tuple(sorted(credit.credit_id for credit in subset)),
                        )
                    )
                return
            walk(index + 1, chosen + [invoices[index]], total + minor_units(invoices[index].amount))
            walk(index + 1, chosen, total)

        walk(0, [], 0)
    return sorted(found)
