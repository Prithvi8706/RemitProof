from pathlib import Path

from remitbench.schema import REVIEW_FAMILIES, dump_case, load_case
from remitbench.validate import validate_case


BENCH = Path(__file__).resolve().parents[2] / "bench"


def test_template_is_a_valid_case_and_is_stored_in_canonical_form():
    path = BENCH / "seed_template.json"
    case = load_case(path)
    assert case.case_id == "TPL00.original.0"
    assert validate_case(case) == []
    assert dump_case(case).encode("utf-8") == path.read_bytes().replace(b"\r\n", b"\n")


def test_template_is_not_picked_up_as_an_example():
    names = sorted(path.name for path in (BENCH / "examples").glob("*.json"))
    assert names == ["EX01.json", "EX02.json", "EX03.json"]


def test_guide_names_every_review_family_every_command_and_both_examples():
    guide = (BENCH / "AUTHORING_GUIDE.md").read_text(encoding="utf-8")
    for family in REVIEW_FAMILIES:
        assert f"`{family}`" in guide
    for phrase in (
        "python backend/scripts/remitbench_validate.py",
        "python backend/scripts/remitbench_labelling.py blind",
        "python backend/scripts/remitbench_labelling.py agreement",
        "bench/seed_template.json",
        "bench/examples/EX01.json",
        "bench/examples/EX02.json",
    ):
        assert phrase in guide
    assert "—" not in guide
