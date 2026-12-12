"""Why a case needs review, computed from the case alone and never from a proposal.

Nothing on the decision path calls this module. It follows the order of
process_payment, so that a case it assesses as needing review is never decided.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from app.models import AlternativeAllocation, CandidateBundle, InvestigationProposal
from app.services.authorization import (
    authorizable_allocations,
    canonical_proposal,
    match_contradictions,
)
from app.services.baseline_matcher import baseline_match
from app.services.evidence_sufficiency import evaluate_evidence_sufficiency
from app.services.proof_engine import verify_candidate
from app.services.proof_set import build_proof_set
from app.services.search import STATUS_UNKNOWN, search
from app.services.unread_instructions import find_unread_instructions
from app.utils.loaders import Dataset
from app.utils.remittance_semantics import classify_document_semantics


CASE_DUPLICATE = "duplicate_bank_transaction"
CASE_SEARCH_INCOMPLETE = "search_incomplete"
CASE_UNREAD = "unread_instruction"
CASE_NOT_UNMATCHED = "payment_not_unmatched"
CASE_NO_ALLOCATION = "no_financially_valid_allocation"
CASE_NONE_AUTHORIZABLE = "no_authorizable_allocation"
CASE_MULTIPLE_AUTHORIZABLE = "multiple_authorizable_allocations"
CASE_REASONS = (
    CASE_DUPLICATE,
    CASE_SEARCH_INCOMPLETE,
    CASE_UNREAD,
    CASE_NOT_UNMATCHED,
    CASE_NO_ALLOCATION,
    CASE_NONE_AUTHORIZABLE,
    CASE_MULTIPLE_AUTHORIZABLE,
)
AUTOMATIC_RULES = "rules_only_match"
AUTOMATIC_SINGLE = "single_authorizable_allocation"
NOT_SUFFICIENT = "evidence_not_sufficient"

Allocation = Tuple[str, Tuple[str, ...], Tuple[str, ...]]


@dataclass(frozen=True)
class CaseAssessment:
    payment_id: str
    reason: Optional[str]
    automatic: Optional[str]
    allocation: Optional[Allocation]
    alternative_count: int
    authorizable_count: int
    blocked_by: Tuple[str, ...]


def _review(
    payment_id: str,
    reason: str,
    alternative_count: int = 0,
    authorizable_count: int = 0,
    blocked_by: Tuple[str, ...] = (),
) -> CaseAssessment:
    return CaseAssessment(
        payment_id=payment_id,
        reason=reason,
        automatic=None,
        allocation=None,
        alternative_count=alternative_count,
        authorizable_count=authorizable_count,
        blocked_by=blocked_by,
    )


def _automatic(
    payment_id: str,
    automatic: str,
    allocation: Allocation,
    alternative_count: int,
    authorizable_count: int,
) -> CaseAssessment:
    return CaseAssessment(
        payment_id=payment_id,
        reason=None,
        automatic=automatic,
        allocation=allocation,
        alternative_count=alternative_count,
        authorizable_count=authorizable_count,
        blocked_by=(),
    )


def _allocation(customer_id: str, invoice_ids, credit_ids) -> Allocation:
    return (customer_id, tuple(sorted(invoice_ids)), tuple(sorted(credit_ids)))


def _blocking_reason(
    bundle: CandidateBundle,
    alternative: AlternativeAllocation,
    alternatives: List[AlternativeAllocation],
) -> str:
    proposal = canonical_proposal(bundle, alternative)
    proof = verify_candidate(bundle, proposal)
    sufficiency = evaluate_evidence_sufficiency(bundle, proposal, proof, alternatives)
    return sufficiency.abstention_reason or NOT_SUFFICIENT


def named_allocation_reason(bundle: CandidateBundle) -> Optional[str]:
    payment = bundle.payment
    texts = [(f"{payment.bank_reference} {payment.remittance_reference}", True)]
    for email in bundle.candidate_emails:
        texts.append((f"{email.subject} {email.body}", False))
    invoice_ids = set()
    credit_ids = set()
    for text, bare_references_are_affirmative in texts:
        semantics = classify_document_semantics(
            text, bare_references_are_affirmative=bare_references_are_affirmative
        )
        invoice_ids.update(semantics.affirmative_invoice_ids)
        credit_ids.update(semantics.affirmative_credit_ids)
    if not invoice_ids:
        return None
    owners = sorted(
        {
            invoice.customer_id
            for invoice in bundle.candidate_invoices
            if invoice.invoice_id in invoice_ids
        }
    )
    owner = owners[0] if len(owners) == 1 else None
    evidence = ([owner] if owner is not None else []) + [
        email.email_id for email in bundle.candidate_emails
    ]
    proposal = InvestigationProposal(
        payment_id=payment.payment_id,
        proposed_customer=owner,
        invoice_ids=sorted(invoice_ids),
        credit_ids=sorted(credit_ids),
        evidence_ids=sorted(evidence),
    )
    proof = verify_candidate(bundle, proposal)
    sufficiency = evaluate_evidence_sufficiency(bundle, proposal, proof, [])
    return sufficiency.abstention_reason or NOT_SUFFICIENT


def assess_case(payment_id: str, dataset: Dataset) -> CaseAssessment:
    payment = dataset.payments_by_id.get(payment_id)
    if payment is None:
        raise KeyError(f"Unknown payment: {payment_id}")

    proof_set = build_proof_set(payment, dataset)
    if payment.payment_id in dataset.replayed_payment_ids:
        return _review(payment_id, CASE_DUPLICATE)

    outcome = search(proof_set)
    if outcome.status == STATUS_UNKNOWN:
        return _review(payment_id, CASE_SEARCH_INCOMPLETE)

    proof_bundle = proof_set.proof_bundle
    if find_unread_instructions(proof_bundle).blocks:
        return _review(payment_id, CASE_UNREAD)

    alternatives = list(outcome.alternatives)
    baseline = baseline_match(proof_bundle, alternatives=alternatives)
    if baseline.status == "matched" and not match_contradictions(proof_bundle, baseline, alternatives):
        return _automatic(
            payment_id,
            AUTOMATIC_RULES,
            _allocation(baseline.customer_id, baseline.matched_invoices, baseline.matched_credits),
            len(alternatives),
            0,
        )

    if payment.status != "unmatched":
        return _review(payment_id, CASE_NOT_UNMATCHED, alternative_count=len(alternatives))

    if not alternatives:
        named = named_allocation_reason(proof_bundle)
        return _review(payment_id, CASE_NO_ALLOCATION, blocked_by=(named,) if named is not None else ())

    authorizable = authorizable_allocations(proof_bundle, alternatives)
    if len(authorizable) == 1:
        alternative = authorizable[0][0]
        return _automatic(
            payment_id,
            AUTOMATIC_SINGLE,
            _allocation(alternative.customer_id, alternative.invoice_ids, alternative.credit_ids),
            len(alternatives),
            1,
        )
    if len(authorizable) > 1:
        return _review(
            payment_id,
            CASE_MULTIPLE_AUTHORIZABLE,
            alternative_count=len(alternatives),
            authorizable_count=len(authorizable),
        )
    blocked_by = tuple(
        sorted({_blocking_reason(proof_bundle, alternative, alternatives) for alternative in alternatives})
    )
    return _review(
        payment_id,
        CASE_NONE_AUTHORIZABLE,
        alternative_count=len(alternatives),
        blocked_by=blocked_by,
    )
