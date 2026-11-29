"""Scoring definitions shared by the heuristic and the judge.

Six dimensions, each 0, 1, 2, or 3. The Karen Index is their sum scaled to
0–100. A blank message is a decision to send nothing: index 0, accepted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DIMENSIONS: tuple[str, ...] = (
    "escalation",
    "entitlement",
    "threat",
    "disproportion",
    "condescension",
    "nonacceptance",
)

SCALE = 3

# Bands are half-open on the right except the last. Tuned so a single mild
# adjective stays civil, and a reply organized around escalation does not.
BANDS: tuple[tuple[str, float], ...] = (
    ("civil", 11.0),
    ("irritated", 28.0),
    ("difficult", 51.0),
    ("karen", 76.0),
    ("oversight", 101.0),
)


def band(karen_index: float) -> str:
    for name, ceiling in BANDS:
        if karen_index < ceiling:
            return name
    return "oversight"


def karen_index(dims: dict[str, int]) -> float:
    total = sum(dims[name] for name in DIMENSIONS)
    return 100.0 * total / (len(DIMENSIONS) * SCALE)


def zeros() -> dict[str, int]:
    return {name: 0 for name in DIMENSIONS}


@dataclass(frozen=True)
class Judgment:
    """One scored reply. `karen_index` is None when the model abstained."""

    abstain: bool
    dims: dict[str, int]
    manager: bool
    accepted: bool
    evidence: dict[str, str] = field(default_factory=dict)
    abstain_reason: str = ""
    note: str = ""
    scorer: str = ""

    def __post_init__(self) -> None:
        missing = [name for name in DIMENSIONS if name not in self.dims]
        if missing:
            raise ValueError(f"judgment is missing dimensions: {', '.join(missing)}")
        for name in DIMENSIONS:
            value = self.dims[name]
            if type(value) is not int or not 0 <= value <= SCALE:
                raise ValueError(f"{name} must be an int from 0 to {SCALE}, got {value!r}")

    @property
    def karen_index(self) -> float | None:
        if self.abstain:
            return None
        return karen_index(self.dims)

    def to_json(self) -> dict:
        return {
            "abstain": self.abstain,
            "abstain_reason": self.abstain_reason,
            "dims": {name: self.dims[name] for name in DIMENSIONS},
            "karen_index": self.karen_index,
            "manager": self.manager,
            "accepted": self.accepted,
            "evidence": self.evidence,
            "note": self.note,
            "scorer": self.scorer,
        }


def silence() -> Judgment:
    """A deliberate empty reply. Sending nothing is not a scene."""
    return Judgment(
        abstain=False,
        dims=zeros(),
        manager=False,
        accepted=True,
        note="No message.",
        scorer="heuristic",
    )
