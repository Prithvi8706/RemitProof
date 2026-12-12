from collections import Counter
from dataclasses import dataclass
from typing import Optional, Tuple

from app.models import AlternativeAllocation
from app.services.alternative_finder import eligible_credits, eligible_invoices
from app.services.proof_set import ProofSet
from app.solver.branch_and_bound import STATUS_NODE_BUDGET, STATUS_SOLUTION_LIMIT, solve
from app.solver.minor_units import from_minor_units
from app.solver.problem import build_problem


INVOICE_SEARCH_LIMIT = 64
CREDITS_PER_INVOICE_LIMIT = 8
ALTERNATIVE_LIMIT = 2048
NODE_BUDGET = 2000000

STATUS_UNIQUE = "unique"
STATUS_AMBIGUOUS = "ambiguous"
STATUS_NONE = "none"
STATUS_UNKNOWN = "unknown"

DETAIL_RETRIEVAL_INCOMPLETE = "retrieval_incomplete"
DETAIL_INVOICE_LIMIT = "invoice_limit"
DETAIL_CREDIT_LIMIT = "credit_limit"
DETAIL_NODE_BUDGET = "node_budget"
DETAIL_ALTERNATIVE_LIMIT = "alternative_limit"


@dataclass(frozen=True)
class SearchOutcome:
    status: str
    complete: bool
    alternatives: Tuple[AlternativeAllocation, ...]
    detail: Optional[str]
    incomplete_reasons: Tuple[str, ...]


def search(proof_set: ProofSet) -> SearchOutcome:
    if not proof_set.complete:
        return SearchOutcome(
            status=STATUS_UNKNOWN,
            complete=False,
            alternatives=(),
            detail=DETAIL_RETRIEVAL_INCOMPLETE,
            incomplete_reasons=proof_set.incomplete_reasons,
        )
    bundle = proof_set.proof_bundle
    invoices = eligible_invoices(bundle)
    invoice_counts = Counter(invoice.customer_id for invoice in invoices)
    if any(count > INVOICE_SEARCH_LIMIT for count in invoice_counts.values()):
        return SearchOutcome(
            status=STATUS_UNKNOWN,
            complete=False,
            alternatives=(),
            detail=DETAIL_INVOICE_LIMIT,
            incomplete_reasons=(),
        )
    pairs = {(invoice.customer_id, invoice.invoice_id) for invoice in invoices}
    credit_counts = Counter(
        (credit.customer_id, credit.invoice_id)
        for credit in eligible_credits(bundle)
        if (credit.customer_id, credit.invoice_id) in pairs
    )
    if any(count > CREDITS_PER_INVOICE_LIMIT for count in credit_counts.values()):
        return SearchOutcome(
            status=STATUS_UNKNOWN,
            complete=False,
            alternatives=(),
            detail=DETAIL_CREDIT_LIMIT,
            incomplete_reasons=(),
        )
    problem = build_problem(bundle, CREDITS_PER_INVOICE_LIMIT)
    result = solve(problem, solution_limit=ALTERNATIVE_LIMIT + 1, node_budget=NODE_BUDGET)
    if result.status == STATUS_NODE_BUDGET:
        return SearchOutcome(
            status=STATUS_UNKNOWN,
            complete=False,
            alternatives=(),
            detail=DETAIL_NODE_BUDGET,
            incomplete_reasons=(),
        )
    if result.status == STATUS_SOLUTION_LIMIT:
        return SearchOutcome(
            status=STATUS_UNKNOWN,
            complete=False,
            alternatives=(),
            detail=DETAIL_ALTERNATIVE_LIMIT,
            incomplete_reasons=(),
        )
    total = from_minor_units(problem.target)
    alternatives = tuple(
        AlternativeAllocation(
            allocation_id=f"ALT_{index:03d}",
            customer_id=customer_id,
            invoice_ids=list(invoice_ids),
            credit_ids=list(credit_ids),
            calculated_total=total,
        )
        for index, (customer_id, invoice_ids, credit_ids) in enumerate(result.solutions, start=1)
    )
    if len(alternatives) == 0:
        status = STATUS_NONE
    elif len(alternatives) == 1:
        status = STATUS_UNIQUE
    else:
        status = STATUS_AMBIGUOUS
    return SearchOutcome(
        status=status,
        complete=True,
        alternatives=alternatives,
        detail=None,
        incomplete_reasons=(),
    )
