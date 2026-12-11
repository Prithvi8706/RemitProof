"""An independent reference for the allocation search: OR-Tools CP-SAT, one model per customer.

The definition of a valid allocation is restated here from the records themselves, and
nothing is taken from app.services or app.solver, so a fault there cannot be shared by this oracle.
Uniqueness is claimed only when the second solve is proven infeasible.
"""

from decimal import Decimal
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from ortools.sat.python import cp_model

from app.models import Credit, Invoice, Payment


Key = Tuple[str, FrozenSet[str], FrozenSet[str]]

VERDICT_NONE = "none"
VERDICT_UNIQUE = "unique"
VERDICT_AMBIGUOUS = "ambiguous"
VERDICT_UNKNOWN = "unknown"


class _Model:
    def __init__(
        self,
        customer_id: str,
        model: cp_model.CpModel,
        taken: Dict[str, cp_model.IntVar],
        used: Dict[str, cp_model.IntVar],
    ) -> None:
        self.customer_id = customer_id
        self.model = model
        self.taken = taken
        self.used = used

    def variables(self) -> List[cp_model.IntVar]:
        return [*self.taken.values(), *self.used.values()]


def _cents(amount: Decimal) -> int:
    return int(amount * 100)


def new_solver(deterministic_limit: Optional[float] = None) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 0
    if deterministic_limit is not None:
        solver.parameters.max_deterministic_time = deterministic_limit
    return solver


def _models(payment: Payment, invoices: Sequence[Invoice], credits: Sequence[Credit]) -> List[_Model]:
    payment_cents = _cents(payment.amount)
    models = []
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
        if not open_invoices:
            continue
        open_ids = {invoice.invoice_id for invoice in open_invoices}
        usable_credits = [
            credit
            for credit in credits
            if credit.customer_id == customer_id
            and credit.status == "valid"
            and credit.consumed_by_payment_id is None
            and credit.currency == payment.currency
            and credit.invoice_id in open_ids
        ]
        model = cp_model.CpModel()
        taken = {invoice.invoice_id: model.NewBoolVar(f"taken_{invoice.invoice_id}") for invoice in open_invoices}
        used = {credit.credit_id: model.NewBoolVar(f"used_{credit.credit_id}") for credit in usable_credits}
        for invoice in open_invoices:
            linked = [credit for credit in usable_credits if credit.invoice_id == invoice.invoice_id]
            if linked:
                model.Add(
                    sum(_cents(credit.amount) * used[credit.credit_id] for credit in linked)
                    <= _cents(invoice.amount) * taken[invoice.invoice_id]
                )
        model.Add(
            sum(_cents(invoice.amount) * taken[invoice.invoice_id] for invoice in open_invoices)
            - sum(_cents(credit.amount) * used[credit.credit_id] for credit in usable_credits)
            == payment_cents
        )
        model.AddBoolOr(list(taken.values()))
        models.append(_Model(customer_id, model, taken, used))
    return models


def _check_valid(status: int) -> None:
    if status == cp_model.MODEL_INVALID:
        raise AssertionError("CP-SAT rejected the model")


class _Recorder(cp_model.CpSolverSolutionCallback):
    def __init__(self, entry: _Model, keys: Set[Key]) -> None:
        cp_model.CpSolverSolutionCallback.__init__(self)
        self._entry = entry
        self._keys = keys

    def on_solution_callback(self) -> None:
        self._keys.add(
            (
                self._entry.customer_id,
                frozenset(name for name, variable in self._entry.taken.items() if self.Value(variable)),
                frozenset(name for name, variable in self._entry.used.items() if self.Value(variable)),
            )
        )


def cpsat_enumerate(
    payment: Payment,
    invoices: Sequence[Invoice],
    credits: Sequence[Credit],
    deterministic_limit: Optional[float] = None,
) -> Tuple[bool, Set[Key]]:
    keys: Set[Key] = set()
    complete = True
    for entry in _models(payment, invoices, credits):
        solver = new_solver(deterministic_limit)
        solver.parameters.enumerate_all_solutions = True
        status = solver.Solve(entry.model, _Recorder(entry, keys))
        _check_valid(status)
        if status not in (cp_model.OPTIMAL, cp_model.INFEASIBLE):
            complete = False
    return complete, keys


def cpsat_two_solve(
    payment: Payment,
    invoices: Sequence[Invoice],
    credits: Sequence[Credit],
    deterministic_limit: Optional[float] = None,
) -> str:
    found = 0
    cut_off = False
    for entry in _models(payment, invoices, credits):
        solver = new_solver(deterministic_limit)
        status = solver.Solve(entry.model)
        _check_valid(status)
        if status == cp_model.INFEASIBLE:
            continue
        if status == cp_model.UNKNOWN:
            cut_off = True
            continue
        found += 1
        variables = entry.variables()
        entry.model.AddBoolOr(
            [variable if solver.Value(variable) == 0 else variable.Not() for variable in variables]
        )
        second = new_solver(deterministic_limit).Solve(entry.model)
        _check_valid(second)
        if second == cp_model.INFEASIBLE:
            continue
        if second == cp_model.UNKNOWN:
            cut_off = True
            continue
        found += 1
    if found >= 2:
        return VERDICT_AMBIGUOUS
    if cut_off:
        return VERDICT_UNKNOWN
    return VERDICT_UNIQUE if found == 1 else VERDICT_NONE
