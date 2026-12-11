import json
from pathlib import Path

from remitbench.leak import SKIPPED_DIRECTORIES, find_leaks, load_fingerprints
from remitbench.seal import fingerprint


REPO_ROOT = Path(__file__).resolve().parents[2]
SECRET = "Kindly knock off the March debit note against this."
PRINTS = {fingerprint(SECRET)}


def _tree(tmp_path):
    root = tmp_path / "tree"
    (root / "docs").mkdir(parents=True)
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "backend" / "tests").mkdir(parents=True)
    (root / "docs" / "clean.md").write_text("Nothing to see here at all today.\n", encoding="utf-8")
    return root


def test_no_fingerprints_means_no_scan(tmp_path):
    root = _tree(tmp_path)
    (root / "docs" / "notes.md").write_text(SECRET + "\n", encoding="utf-8")
    assert find_leaks(root, set()) == []


def test_a_copied_sentence_is_found_in_prose_markup_code_comments_and_json(tmp_path):
    root = _tree(tmp_path)
    (root / "docs" / "notes.md").write_text(f"Intro line.\n\n> {SECRET}\n", encoding="utf-8")
    (root / "docs" / "list.md").write_text(
        "- KINDLY  knock off the march debit note against this\n", encoding="utf-8"
    )
    (root / "backend" / "tests" / "test_x.py").write_text(f"# {SECRET}\nx = 1\n", encoding="utf-8")
    (root / "backend" / "tests" / "fixture.json").write_text(
        json.dumps({"emails": [{"body": f"Hello. {SECRET} Thanks."}]}), encoding="utf-8"
    )
    assert find_leaks(root, PRINTS) == [
        "backend/tests/fixture.json",
        "backend/tests/test_x.py",
        "docs/list.md",
        "docs/notes.md",
    ]


def test_skipped_directories_other_suffixes_and_unreadable_files_are_ignored(tmp_path):
    root = _tree(tmp_path)
    (root / "node_modules" / "pkg" / "readme.md").write_text(SECRET + "\n", encoding="utf-8")
    (root / "docs" / "image.png").write_text(SECRET + "\n", encoding="utf-8")
    (root / "docs" / "broken.md").write_bytes(b"\xff\xfe" + SECRET.encode("utf-16-le"))
    (root / "docs" / "broken.json").write_text("{" + SECRET, encoding="utf-8")
    assert "node_modules" in SKIPPED_DIRECTORIES
    assert ".git" in SKIPPED_DIRECTORIES
    assert find_leaks(root, PRINTS) == ["docs/broken.json"]


def test_a_different_sentence_is_not_a_leak(tmp_path):
    root = _tree(tmp_path)
    (root / "docs" / "notes.md").write_text(
        "Kindly knock off the April debit note against this.\n", encoding="utf-8"
    )
    assert find_leaks(root, PRINTS) == []


def test_fingerprint_file_is_optional(tmp_path):
    assert load_fingerprints(tmp_path / "missing.json") == set()
    path = tmp_path / "TEST_FINGERPRINTS.json"
    path.write_text(json.dumps({"schema_version": 1, "min_words": 5, "sha256": ["a", "b"]}), encoding="utf-8")
    assert load_fingerprints(path) == {"a", "b"}


def test_the_repository_contains_no_sentence_of_the_sealed_test_split():
    fingerprints = load_fingerprints(REPO_ROOT / "bench" / "TEST_FINGERPRINTS.json")
    assert find_leaks(REPO_ROOT, fingerprints) == []


def test_gitignore_names_the_usual_places_for_a_local_copy():
    lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "bench/test/" in lines
    assert "bench/sealed/" in lines
