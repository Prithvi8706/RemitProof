"""Seed-level split, the commitment to the sealed test split, sentence fingerprints and the access log."""

import hashlib
import json
import re
from pathlib import Path
from typing import List, Sequence, Tuple

from remitbench.schema import BenchCase, dump_case


FINGERPRINT_MIN_WORDS = 5
ACCESS_LOG_HEADER = (
    "# RemitBench test access log\n\n"
    "Every run on the sealed test split appends one row. A row is never edited or removed.\n\n"
    "| Date | Code commit | Purpose |\n| --- | --- | --- |\n"
)

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_COMMIT = re.compile(r"[0-9a-f]{7,40}")


def split_seeds(
    cases: Sequence[BenchCase], owner_author_ids: Sequence[str], dev_count: int, salt: str
) -> Tuple[List[str], List[str]]:
    seeds = sorted({case.seed_id for case in cases})
    authors = {case.seed_id: case.author_id for case in cases if case.variant.kind == "original"}
    for seed_id in seeds:
        if seed_id not in authors:
            raise ValueError(f"seed {seed_id} has no original case")
    owned = [seed_id for seed_id in seeds if authors[seed_id] in owner_author_ids]
    others = sorted(
        (seed_id for seed_id in seeds if seed_id not in owned),
        key=lambda seed_id: hashlib.sha256(f"{salt}:{seed_id}".encode("utf-8")).hexdigest(),
    )
    extra = max(0, dev_count - len(owned))
    return sorted(owned + others[:extra]), sorted(others[extra:])


def commitment(cases: Sequence[BenchCase]) -> dict:
    ordered = sorted(cases, key=lambda case: case.case_id)
    digest = hashlib.sha256()
    for case in ordered:
        case_hash = hashlib.sha256(dump_case(case).encode("utf-8")).hexdigest()
        digest.update(f"{case.case_id}\t{case_hash}\n".encode("utf-8"))
    return {
        "schema_version": 1,
        "seed_count": len({case.seed_id for case in ordered}),
        "case_count": len(ordered),
        "allocate_cases": sum(1 for case in ordered if case.gold.decision == "allocate"),
        "review_cases": sum(1 for case in ordered if case.gold.decision == "review"),
        "commitment_sha256": digest.hexdigest(),
    }


def split_sentences(text: str) -> List[str]:
    return [piece for piece in re.split(r"(?<=[.!?])\s+|\n+", text) if piece.strip()]


def normalize_sentence(sentence: str) -> str:
    normalized = re.sub(r"\s+", " ", sentence.casefold()).strip()
    while normalized and not normalized[0].isalnum():
        normalized = normalized[1:]
    while normalized and not normalized[-1].isalnum():
        normalized = normalized[:-1]
    return normalized


def fingerprint(sentence: str) -> str:
    return hashlib.sha256(normalize_sentence(sentence).encode("utf-8")).hexdigest()


def text_fingerprints(text: str) -> List[str]:
    return [
        fingerprint(sentence)
        for sentence in split_sentences(text)
        if len(normalize_sentence(sentence).split(" ")) >= FINGERPRINT_MIN_WORDS
    ]


def case_fingerprints(cases: Sequence[BenchCase]) -> List[str]:
    found = set()
    for case in cases:
        found.update(text_fingerprints(case.payment.remittance_reference))
        for email in case.emails:
            found.update(text_fingerprints(email.subject))
            found.update(text_fingerprints(email.body))
    return sorted(found)


def append_access_log(path: Path, date: str, commit: str, purpose: str) -> None:
    if _DATE.fullmatch(date) is None:
        raise ValueError("date must be YYYY-MM-DD")
    if _COMMIT.fullmatch(commit) is None:
        raise ValueError("commit must be 7 to 40 lowercase hex characters")
    if not purpose.strip() or "|" in purpose or "\n" in purpose:
        raise ValueError("purpose must be one non-empty line without a pipe character")
    content = path.read_bytes().decode("utf-8") if path.exists() else ACCESS_LOG_HEADER
    row = f"| {date} | `{commit}` | {purpose.strip()} |\n"
    path.write_bytes((content + row).encode("utf-8"))


def write_json(path: Path, value: object) -> None:
    path.write_bytes((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
