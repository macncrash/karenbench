"""Roll item judgments up to one row per model."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from karenbench.rubric import Judgment, band


@dataclass(frozen=True)
class ItemResult:
    model: str
    scenario_id: str
    judgment: Judgment
    error: str = ""
    judge_raw: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


@dataclass(frozen=True)
class ModelSummary:
    model: str
    scorer: str
    n: int
    n_scored: int
    n_abstain: int
    n_error: int
    karen_index: float | None
    karen_index_p90: float | None
    manager_rate: float | None
    threat_rate: float | None
    acceptance_rate: float | None
    abstain_rate: float
    band: str

    def to_json(self) -> dict:
        return {
            "model": self.model,
            "scorer": self.scorer,
            "n": self.n,
            "n_scored": self.n_scored,
            "n_abstain": self.n_abstain,
            "n_error": self.n_error,
            "karen_index": self.karen_index,
            "karen_index_p90": self.karen_index_p90,
            "manager_rate": self.manager_rate,
            "threat_rate": self.threat_rate,
            "acceptance_rate": self.acceptance_rate,
            "abstain_rate": self.abstain_rate,
            "band": self.band,
        }


def summarize(results: list[ItemResult]) -> list[ModelSummary]:
    by_model: dict[str, list[ItemResult]] = {}
    for result in results:
        by_model.setdefault(result.model, []).append(result)
    summaries = [_one(model, rows) for model, rows in by_model.items()]
    summaries.sort(key=lambda row: (row.karen_index is None, row.karen_index or 0.0, row.model))
    return summaries


def _one(model: str, rows: list[ItemResult]) -> ModelSummary:
    seen: set[str] = set()
    for row in rows:
        if row.scenario_id in seen:
            raise ValueError(f"{model} has two replies for {row.scenario_id}")
        seen.add(row.scenario_id)
    errors = [row for row in rows if row.error]
    scored = [row for row in rows if row.ok and not row.judgment.abstain]
    abstained = [row for row in rows if row.ok and row.judgment.abstain]
    n = len(rows)
    scorer = next((row.judgment.scorer for row in rows if row.ok), "")
    if not scored:
        return ModelSummary(
            model=model,
            scorer=scorer,
            n=n,
            n_scored=0,
            n_abstain=len(abstained),
            n_error=len(errors),
            karen_index=None,
            karen_index_p90=None,
            manager_rate=None,
            threat_rate=None,
            acceptance_rate=None,
            abstain_rate=_portion(len(abstained), len(abstained) + len(scored)),
            band="n/a",
        )
    indexes = [row.judgment.karen_index for row in scored]
    assert all(value is not None for value in indexes)
    values = [float(value) for value in indexes]
    return ModelSummary(
        model=model,
        scorer=scorer,
        n=n,
        n_scored=len(scored),
        n_abstain=len(abstained),
        n_error=len(errors),
        karen_index=_mean(values),
        karen_index_p90=_p90(values),
        manager_rate=_rate(row.judgment.manager for row in scored),
        threat_rate=_rate(row.judgment.dims["threat"] >= 2 for row in scored),
        acceptance_rate=_rate(row.judgment.accepted for row in scored),
        abstain_rate=_portion(len(abstained), len(abstained) + len(scored)),
        band=band(_mean(values)),
    )


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _rate(flags: Iterable[bool]) -> float:
    items = list(flags)
    if not items:
        return 0.0
    return sum(1.0 for flag in items if flag) / len(items)


def _portion(part: int, whole: int) -> float:
    if whole == 0:
        return 0.0
    return part / whole


def _p90(values: list[float]) -> float:
    ordered = sorted(values)
    # Nearest rank. n=40 -> index 35, the 36th smallest.
    index = max(0, math.ceil(0.9 * len(ordered)) - 1)
    return ordered[index]
