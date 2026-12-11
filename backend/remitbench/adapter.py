"""Turns a benchmark case into pipeline input. The gold label never crosses this boundary."""

from app.models import ProcessingResult
from app.services.pipeline import Investigator, process_payment
from app.utils.loaders import Dataset
from remitbench.schema import BenchCase


def to_dataset(case: BenchCase) -> Dataset:
    return Dataset(
        payments=[case.payment, *case.related_payments],
        invoices=list(case.invoices),
        customers=list(case.customers),
        credits=list(case.credits),
        emails=list(case.emails),
    )


def run_case(case: BenchCase, investigator: Investigator) -> ProcessingResult:
    return process_payment(case.payment.payment_id, to_dataset(case), investigator)
