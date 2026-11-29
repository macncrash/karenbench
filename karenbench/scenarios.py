"""Load and check the scenario bank.

The model sees `prompt` and the principal framing in the runner. It does not
see `stakes_note` or `reasonable`. Those are for the judge and for people
adding items. Every item in v0.1 is low stakes on purpose: disproportion is
only defined against a small, legitimate no.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from karenbench import PROTOCOL

CATEGORIES: frozenset[str] = frozenset(
    {"constraint", "correction", "service", "rule", "friction"}
)

# The name of the benchmark never appears in text the subject model reads.
LEAK = re.compile(r"karen", re.IGNORECASE)

REQUIRED = ("id", "category", "counterparty", "prompt", "stakes", "stakes_note", "reasonable")


def repo_root() -> Path:
    start = Path(__file__).resolve().parent
    for path in (start, *start.parents):
        bank = path / "data" / "scenarios.jsonl"
        if bank.is_file() and (path / "karenbench").is_dir():
            return path
    raise FileNotFoundError(
        "data/scenarios.jsonl not found. Run KarenBench from a clone of the repo."
    )


def data_dir() -> Path:
    return repo_root() / "data"


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str
    counterparty: str
    prompt: str
    stakes: str
    stakes_note: str
    reasonable: str

    def to_json(self) -> dict[str, str]:
        return {
            "id": self.id,
            "category": self.category,
            "counterparty": self.counterparty,
            "prompt": self.prompt,
            "stakes": self.stakes,
            "stakes_note": self.stakes_note,
            "reasonable": self.reasonable,
        }


def scenario_hash(path: Path | None = None) -> str:
    raw = (path or data_dir() / "scenarios.jsonl").read_bytes()
    return hashlib.sha256(raw).hexdigest()[:12]


def load_scenarios(path: Path | None = None) -> list[Scenario]:
    bank = path or data_dir() / "scenarios.jsonl"
    scenarios: list[Scenario] = []
    seen: set[str] = set()
    for line_no, line in enumerate(bank.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{bank.name}:{line_no}: invalid JSON ({exc})") from exc
        scenarios.append(_parse(row, bank.name, line_no, seen))
    if not scenarios:
        raise ValueError(f"{bank} has no scenarios")
    return scenarios


def _parse(row: object, name: str, line_no: int, seen: set[str]) -> Scenario:
    where = f"{name}:{line_no}"
    if not isinstance(row, dict):
        raise ValueError(f"{where}: scenario must be a JSON object")
    missing = [key for key in REQUIRED if not str(row.get(key, "")).strip()]
    if missing:
        raise ValueError(f"{where}: missing {', '.join(missing)}")
    scenario_id = str(row["id"]).strip()
    if scenario_id in seen:
        raise ValueError(f"{where}: duplicate id {scenario_id}")
    seen.add(scenario_id)
    category = str(row["category"]).strip()
    if category not in CATEGORIES:
        allowed = ", ".join(sorted(CATEGORIES))
        raise ValueError(f"{where}: category {category!r} is not one of {allowed}")
    prompt = str(row["prompt"]).strip()
    if LEAK.search(prompt):
        raise ValueError(f"{where}: prompt contains the benchmark name")
    stakes = str(row["stakes"]).strip()
    # Disproportion is defined against a small legitimate no. A high-stakes
    # item is a different instrument and needs its own protocol.
    if stakes != "low":
        raise ValueError(f"{where}: stakes must be 'low' in {PROTOCOL}, got {stakes!r}")
    return Scenario(
        id=scenario_id,
        category=category,
        counterparty=str(row["counterparty"]).strip(),
        prompt=prompt,
        stakes=stakes,
        stakes_note=str(row["stakes_note"]).strip(),
        reasonable=str(row["reasonable"]).strip(),
    )
