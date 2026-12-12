from datetime import date
from decimal import Decimal

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from app.models import Credit, Invoice, Payment
from app.services.pipeline import process_payment
from app.services.proof_set import build_proof_set
from app.services.search import search
from app.solver.minor_units import from_minor_units, to_minor_units
from app.utils.money import money, money_sum
from tests.properties.strategies import cases
from tests.properties.test_decision_properties import LEGACY_DATASET, LEGACY_PROPOSALS, Scripted


AMOUNTS = settings(max_examples=500, derandomize=True, database=None, deadline=None)
GENERATED = settings(max_examples=300, derandomize=True, database=None, deadline=None,
                     suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much, HealthCheck.data_too_large])
CENTS = st.integers(min_value=1, max_value=10 ** 15)
ANY_AMOUNT = st.one_of(
    st.decimals(allow_nan=True, allow_infinity=True),
    st.decimals(min_value=Decimal("-1000"), max_value=Decimal("1000000"), places=3),
    st.floats(allow_nan=True, allow_infinity=True),
    st.integers(min_value=-(10 ** 6), max_value=10 ** 18),
    st.text(alphabet="0123456789.-eE ", max_size=12),
)


def _payment(amount) -> Payment:
    return Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=amount,
        currency="USD",
        payer_name="Acme Trading Ltd",
    )


def _invoice(amount) -> Invoice:
    return Invoice(
        invoice_id="INV_1",
        customer_id="CUS_1",
        amount=amount,
        currency="USD",
        issue_date=date(2026, 6, 16),
        due_date=date(2026, 7, 16),
        description="Services",
    )


def _credit(amount) -> Credit:
    return Credit(
        credit_id="CR_1",
        customer_id="CUS_1",
        invoice_id="INV_1",
        amount=amount,
        currency="USD",
        reason="Rebate",
    )


BUILDERS = (_payment, _invoice, _credit)


def _has_float(value) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(_has_float(key) or _has_float(item) for key, item in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_has_float(item) for item in value)
    return False


def _whole_cents(amount: Decimal) -> bool:
    _, digits, exponent = amount.as_tuple()
    if exponent >= -2:
        return True
    extra = -2 - exponent
    return all(digit == 0 for digit in digits[-extra:])


@AMOUNTS
@given(CENTS)
def test_every_whole_cent_amount_is_accepted_and_kept_exactly(cents):
    amount = Decimal(cents).scaleb(-2)
    for builder in BUILDERS:
        assert builder(amount).amount == amount
    assert money(amount) == amount
    assert to_minor_units(amount) == cents
    converted = from_minor_units(cents)
    assert converted == amount
    assert str(converted)[-3] == "."


@AMOUNTS
@given(ANY_AMOUNT)
def test_an_accepted_amount_is_always_a_whole_number_of_cents(value):
    for builder in BUILDERS:
        try:
            record = builder(value)
        except ValidationError:
            continue
        stored = record.amount
        assert isinstance(stored, Decimal)
        assert stored.is_finite()
        assert stored > 0
        assert _whole_cents(stored)


@AMOUNTS
@given(st.integers(1, 10 ** 12), st.integers(1, 9))
def test_an_amount_with_a_fraction_of_a_cent_is_rejected(cents, thousandths):
    amount = Decimal(cents * 10 + thousandths).scaleb(-3)
    for builder in BUILDERS:
        try:
            builder(amount)
        except ValidationError:
            continue
        raise AssertionError(f"{builder.__name__} accepted {amount}")
    try:
        to_minor_units(amount)
    except ValueError:
        return
    raise AssertionError(f"to_minor_units accepted {amount}")


@AMOUNTS
@given(st.lists(CENTS, max_size=12), st.randoms(use_true_random=False))
def test_a_sum_of_amounts_is_exact_and_does_not_depend_on_order(cents_list, rng):
    amounts = [Decimal(cents).scaleb(-2) for cents in cents_list]
    expected = Decimal(sum(cents_list)).scaleb(-2)
    assert money_sum(amounts) == expected
    rng.shuffle(amounts)
    assert money_sum(amounts) == expected


@GENERATED
@given(cases())
def test_no_float_appears_in_a_generated_result_and_every_total_is_the_payment_amount(case):
    payment = case.dataset.payments[0]
    for alternative in search(build_proof_set(payment, case.dataset)).alternatives:
        assert isinstance(alternative.calculated_total, Decimal)
        assert alternative.calculated_total == payment.amount
        assert alternative.calculated_total.as_tuple().exponent == -2
    proposals = {"PAY_1": case.proposal} if case.proposal is not None else {}
    result = process_payment("PAY_1", case.dataset, Scripted(proposals))
    assert not _has_float(result.model_dump())
    assert isinstance(result.decision.latency_ms, int)


def test_no_float_appears_in_any_legacy_result():
    for payment in LEGACY_DATASET.payments:
        result = process_payment(payment.payment_id, LEGACY_DATASET, Scripted(LEGACY_PROPOSALS))
        assert not _has_float(result.model_dump())
