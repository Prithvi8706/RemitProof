"""Depth-first branch and bound over a Problem: every exact allocation and the number of nodes visited.

Bound 1 (overshoot) cuts when the running net is above the target: every option net is zero or more.
Bound 2 (undershoot) cuts when the running net plus the full amounts of the remaining items is below
the target: every option net is at most its invoice amount. Both comparisons are strict.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from app.solver.problem import Group, Problem


STATUS_COMPLETE = "complete"
STATUS_SOLUTION_LIMIT = "solution_limit"
STATUS_NODE_BUDGET = "node_budget"

Solution = Tuple[str, Tuple[str, ...], Tuple[str, ...]]


@dataclass(frozen=True)
class SolveResult:
    status: str
    solutions: Tuple[Solution, ...]
    nodes: int


class _Stop(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


class _Search:
    def __init__(self, target: int, solution_limit: Optional[int], node_budget: Optional[int]) -> None:
        self.target = target
        self.solution_limit = solution_limit
        self.node_budget = node_budget
        self.nodes = 0
        self.solutions: List[Solution] = []

    def run_group(self, group: Group) -> None:
        items = group.items
        count = len(items)
        reach = [0] * (count + 1)
        for index in range(count - 1, -1, -1):
            reach[index] = reach[index + 1] + items[index].amount
        taken_invoices: List[str] = []
        taken_credits: List[str] = []

        def visit(index: int, net: int) -> None:
            if self.node_budget is not None and self.nodes >= self.node_budget:
                raise _Stop(STATUS_NODE_BUDGET)
            self.nodes += 1
            if net > self.target:
                return
            if net + reach[index] < self.target:
                return
            if index == count:
                self.solutions.append(
                    (group.customer_id, tuple(sorted(taken_invoices)), tuple(sorted(taken_credits)))
                )
                if self.solution_limit is not None and len(self.solutions) >= self.solution_limit:
                    raise _Stop(STATUS_SOLUTION_LIMIT)
                return
            item = items[index]
            for option in item.options:
                taken_invoices.append(item.invoice_id)
                taken_credits.extend(option.credit_ids)
                visit(index + 1, net + option.net)
                del taken_credits[len(taken_credits) - len(option.credit_ids):]
                taken_invoices.pop()
            visit(index + 1, net)

        visit(0, 0)


def solve(
    problem: Problem,
    solution_limit: Optional[int] = None,
    node_budget: Optional[int] = None,
) -> SolveResult:
    if solution_limit is not None and solution_limit < 1:
        raise ValueError("solution_limit must be at least 1")
    if node_budget is not None and node_budget < 1:
        raise ValueError("node_budget must be at least 1")
    if not problem.groups:
        return SolveResult(status=STATUS_COMPLETE, solutions=(), nodes=0)
    if problem.target < 1:
        raise ValueError("target must be at least 1")
    search = _Search(problem.target, solution_limit, node_budget)
    status = STATUS_COMPLETE
    try:
        for group in problem.groups:
            search.run_group(group)
    except _Stop as stop:
        status = stop.status
    return SolveResult(status=status, solutions=tuple(sorted(search.solutions)), nodes=search.nodes)
