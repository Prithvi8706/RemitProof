"""Leak guard: finds any sentence of the sealed test split in the repository's text files.

The repository holds only one-way fingerprints of the test sentences, never the text.
"""

import json
from pathlib import Path
from typing import Iterator, List, Set

from remitbench.seal import text_fingerprints


TEXT_SUFFIXES = (
    ".py", ".md", ".json", ".txt", ".ts", ".tsx", ".js", ".mjs", ".yml", ".yaml",
    ".toml", ".ini", ".in", ".lock", ".css", ".html", ".csv",
)
SKIPPED_DIRECTORIES = (
    ".git", "node_modules", ".next", "out", ".venv", "venv", "__pycache__",
    ".pytest_cache", ".hypothesis", ".mypy_cache", ".ruff_cache",
)


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def file_fingerprints(path: Path) -> Set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return set()
    found = set(text_fingerprints(text))
    if path.suffix == ".json":
        try:
            value = json.loads(text)
        except ValueError:
            return found
        for string in _strings(value):
            found.update(text_fingerprints(string))
    return found


def find_leaks(root: Path, fingerprints: Set[str]) -> List[str]:
    if not fingerprints:
        return []
    leaks = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in SKIPPED_DIRECTORIES for part in relative.parts):
            continue
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        if file_fingerprints(path) & fingerprints:
            leaks.append(relative.as_posix())
    return leaks


def load_fingerprints(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8"))["sha256"])
