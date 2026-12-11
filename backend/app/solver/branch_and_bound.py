"""Depth-first branch and bound over a Problem: every exact allocation and the number of nodes visited.

Bound 1 (overshoot) cuts when the running net is above the target: every option net is zero or more.
Bound 2 (undershoot) cuts when the running net plus the full amounts of the remaining items is below
the target: every option net is at most its invoice amount. Both comparisons are strict.
"""

from dataclasses import dataclass
from typing import List, Tuple

from app.solver.problem import Group, Problem


STATUS_COMPLETE = "complete"

Solution = Tuple[str, Tuple[str, ...], Tuple[str, ...]]


@dataclass(frozen=True)
class SolveResult:
    status: str
    solutions: Tuple[Solution, ...]
    nodes: int


class _Search:
    def __init__(self, target: int) -> None:
        self.target = target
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
            self.nodes += 1
            if net > self.target:
                return
            if net + reach[index] < self.target:
                return
            if index == count:
                self.solutions.append(
                    (group.customer_id, tuple(sorted(taken_invoices)), tuple(sorted(taken_credits)))
                )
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


def solve(problem: Problem) -> SolveResult:
    if not problem.groups:
        return SolveResult(status=STATUS_COMPLETE, solutions=(), nodes=0)
    if problem.target < 1:
        raise ValueError("target must be at least 1")
    search = _Search(problem.target)
    for group in problem.groups:
        search.run_group(group)
    return SolveResult(status=STATUS_COMPLETE, solutions=tuple(sorted(search.solutions)), nodes=search.nodes)
