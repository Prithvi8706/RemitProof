"""Baseline systems for comparison. None of them is the product.

basic_validation: a model proposal accepted on arithmetic and record state alone.
llm_abstain: a model alone, allowed to abstain, with no check at all.
"""

from app.services.ai_investigator import InvestigatorError
from app.services.pipeline import Investigator
from app.services.proof_set import build_proof_set
from remitbench.adapter import to_dataset
from remitbench.oracle import valid_allocations
from remitbench.schema import BenchCase
from remitbench.systems import System, SystemDecision, allocate, review


def basic_validation(investigator: Investigator) -> System:
    def system(case: BenchCase) -> SystemDecision:
        bundle = build_proof_set(case.payment, to_dataset(case)).prompt_bundle
        try:
            proposal = investigator.investigate(bundle)
        except InvestigatorError:
            return review(case, "investigator_unavailable")
        if proposal.proposed_customer is None or not proposal.invoice_ids:
            return review(case, "no_proposal")
        proposed = (
            proposal.proposed_customer,
            tuple(sorted(proposal.invoice_ids)),
            tuple(sorted(proposal.credit_ids)),
        )
        if proposed not in valid_allocations(case):
            return review(case, "not_an_exact_allocation")
        return allocate(case, *proposed)

    return system
