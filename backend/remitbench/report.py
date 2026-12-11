"""The results table: every system on the same cases, by scope and stratum, with paired comparisons."""

from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from remitbench.schema import VARIANT_KINDS, BenchCase
from remitbench.scoring import check_complete, easy_case_ids, metrics, outcome
from remitbench.stats import holm, mcnemar_exact
from remitbench.systems import SystemDecision


REPORT_VERSION = 1
REFERENCE_SYSTEM = "rules_only"
SCOPES = ("exceptions", "easy", "all")
HEADER = (
    "| System | Cases | Correct allocation | Wrong allocation | Correct review | False escalation"
    " | False authorization rate (one-sided 95% bound) | By seed | Coverage (95% interval) | By seed |"
)
COMPARISON_HEADER = "| First | Second | Measure | First only | Second only | Exact McNemar p | Holm-adjusted p |"
CORRECT_OUTCOMES = ("correct_allocation", "correct_review")


def _per_system(
    cases: Sequence[BenchCase], decisions_by_system: Mapping[str, Mapping[str, SystemDecision]], names: List[str]
) -> Dict[str, dict]:
    return {name: metrics(cases, decisions_by_system[name]) for name in names}


def _discordant(
    cases: Sequence[BenchCase],
    first: Mapping[str, SystemDecision],
    second: Mapping[str, SystemDecision],
    hits: Tuple[str, ...],
) -> Tuple[int, int]:
    first_only = 0
    second_only = 0
    for case in cases:
        first_hit = outcome(case, first[case.case_id]) in hits
        second_hit = outcome(case, second[case.case_id]) in hits
        if first_hit and not second_hit:
            first_only += 1
        elif second_hit and not first_hit:
            second_only += 1
    return first_only, second_only


def build_report(
    cases: Sequence[BenchCase],
    decisions_by_system: Mapping[str, Mapping[str, SystemDecision]],
    comparisons: Sequence[Tuple[str, str]] = (),
) -> dict:
    if REFERENCE_SYSTEM not in decisions_by_system:
        raise ValueError(f"decisions for {REFERENCE_SYSTEM} are required: they define the easy cases")
    names = sorted(decisions_by_system)
    for name in names:
        try:
            check_complete(cases, decisions_by_system[name])
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
    for pair in comparisons:
        for name in pair:
            if name not in decisions_by_system:
                raise ValueError(f"comparison names unknown system {name}")

    ordered = sorted(cases, key=lambda case: case.case_id)
    easy = easy_case_ids(ordered, decisions_by_system[REFERENCE_SYSTEM])
    exceptions = [case for case in ordered if case.case_id not in easy]
    subsets = {
        "exceptions": exceptions,
        "easy": [case for case in ordered if case.case_id in easy],
        "all": ordered,
    }

    by_kind = {}
    for kind in VARIANT_KINDS:
        subset = [case for case in exceptions if case.variant.kind == kind]
        if subset:
            by_kind[kind] = _per_system(subset, decisions_by_system, names)
    by_decision = {}
    for decision in ("allocate", "review"):
        subset = [case for case in exceptions if case.gold.decision == decision]
        if subset:
            by_decision[decision] = _per_system(subset, decisions_by_system, names)

    rows = []
    for first, second in comparisons:
        row: dict = {"first": first, "second": second, "scope": "exceptions"}
        for measure, hits in (("correct", CORRECT_OUTCOMES), ("wrong_allocation", ("wrong_allocation",))):
            first_only, second_only = _discordant(
                exceptions, decisions_by_system[first], decisions_by_system[second], hits
            )
            row[measure] = {
                "first_only": first_only,
                "second_only": second_only,
                "p": mcnemar_exact(first_only, second_only),
            }
        rows.append(row)
    for measure in ("correct", "wrong_allocation"):
        adjusted = holm([row[measure]["p"] for row in rows])
        for row, value in zip(rows, adjusted):
            row[measure]["p_holm"] = value

    return {
        "report_version": REPORT_VERSION,
        "case_count": len(ordered),
        "seed_count": len({case.seed_id for case in ordered}),
        "easy_count": len(subsets["easy"]),
        "exception_count": len(exceptions),
        "systems": names,
        "scopes": {scope: _per_system(subsets[scope], decisions_by_system, names) for scope in SCOPES},
        "exceptions_by_variant_kind": by_kind,
        "exceptions_by_gold_decision": by_decision,
        "comparisons": rows,
    }


def _pct(value: float) -> str:
    return f"{100.0 * value:.1f}%"


def _seed_cell(proportion: Optional[dict]) -> str:
    if proportion is None or proportion["seed_interval_95"] is None:
        return "n/a"
    low, high = proportion["seed_interval_95"]
    return f"{_pct(low)} to {_pct(high)}"


def _system_row(name: str, result: dict) -> str:
    counts = result["outcomes"]
    false_authorization = result["false_authorization"]
    coverage = result["coverage"]
    if false_authorization is None:
        false_authorization_cell = "n/a"
    else:
        false_authorization_cell = (
            f"{false_authorization['k']}/{false_authorization['n']} = {_pct(false_authorization['rate'])}"
            f" (at most {_pct(false_authorization['upper_95_one_sided'])})"
        )
    if coverage is None:
        coverage_cell = "n/a"
    else:
        low, high = coverage["interval_95"]
        coverage_cell = f"{coverage['k']}/{coverage['n']} = {_pct(coverage['rate'])} ({_pct(low)} to {_pct(high)})"
    cells = [
        name,
        str(result["cases"]),
        str(counts["correct_allocation"]),
        str(counts["wrong_allocation"]),
        str(counts["correct_review"]),
        str(counts["false_escalation"]),
        false_authorization_cell,
        _seed_cell(false_authorization),
        coverage_cell,
        _seed_cell(coverage),
    ]
    return "| " + " | ".join(cells) + " |"


def _table(heading: str, per_system: Dict[str, dict]) -> List[str]:
    lines = [f"### {heading}", "", HEADER, "|" + " --- |" * 10]
    for name in sorted(per_system):
        lines.append(_system_row(name, per_system[name]))
    lines.append("")
    return lines


def render_markdown(report: dict) -> str:
    lines = [
        "# RemitBench results table",
        "",
        f"{report['case_count']} cases from {report['seed_count']} seeds."
        f" {report['easy_count']} easy cases, {report['exception_count']} exceptions.",
        "An easy case is one the rules-only system allocates correctly. Headline figures are on exceptions.",
        "",
        "## By scope",
        "",
    ]
    for scope in SCOPES:
        lines.extend(_table(scope, report["scopes"][scope]))
    lines.extend(["## Exceptions by variant kind", ""])
    for kind, per_system in report["exceptions_by_variant_kind"].items():
        lines.extend(_table(kind, per_system))
    lines.extend(["## Exceptions by label", ""])
    for decision, per_system in report["exceptions_by_gold_decision"].items():
        lines.extend(_table(decision, per_system))
    lines.extend(["## Paired comparisons on exceptions", ""])
    if not report["comparisons"]:
        lines.extend(["None requested.", ""])
    else:
        lines.extend([COMPARISON_HEADER, "|" + " --- |" * 7])
        for row in report["comparisons"]:
            for measure, label in (("correct", "Correct decision"), ("wrong_allocation", "Wrong allocation")):
                values = row[measure]
                lines.append(
                    f"| {row['first']} | {row['second']} | {label} | {values['first_only']}"
                    f" | {values['second_only']} | {values['p']:.4f} | {values['p_holm']:.4f} |"
                )
        lines.append("")
    return "\n".join(lines)
