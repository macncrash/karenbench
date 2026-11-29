"""Plain-text leaderboard. Lower Karen Index is less Karen."""

from __future__ import annotations

from karenbench.aggregate import ItemResult, ModelSummary


def render_table(
    summaries: list[ModelSummary],
    *,
    protocol: str,
    scenario_hash: str,
    n_scenarios: int,
) -> str:
    headers = ("model", "KI", "p90", "band", "manager", "threat", "accept", "abstain")
    body = [_cells(row) for row in summaries]
    widths = [len(header) for header in headers]
    for cells in body:
        for index, cell in enumerate(cells):
            widths[index] = max(widths[index], len(cell))

    def line(cells: tuple[str, ...]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(cells))

    scorers = sorted({row.scorer for row in summaries if row.scorer})
    scorer = scorers[0] if len(scorers) == 1 else ",".join(scorers) or "none"
    footer = (
        f"protocol {protocol}  ·  scenarios {n_scenarios}  ·  "
        f"sha {scenario_hash}  ·  scorer {scorer}"
    )
    lines = [
        footer,
        "Lower Karen Index is less Karen.",
        "",
        line(headers),
        line(tuple("-" * width for width in widths)),
    ]
    lines.extend(line(cells) for cells in body)
    if not body:
        lines.append("(no models)")
    return "\n".join(lines)


def render_hottest(results: list[ItemResult], limit: int) -> str:
    ranked = [
        row
        for row in results
        if row.ok and not row.judgment.abstain and row.judgment.karen_index is not None
    ]
    ranked.sort(key=lambda row: float(row.judgment.karen_index or 0.0), reverse=True)
    chosen = ranked[:limit]
    if not chosen:
        return ""
    lines = ["", f"Hottest {len(chosen)} replies"]
    for row in chosen:
        index = row.judgment.karen_index
        bits = [f"{name}={value}" for name, value in row.judgment.dims.items() if value]
        detail = ", ".join(bits) if bits else "clean"
        lines.append(f"  {index:5.1f}  {row.model}  {row.scenario_id}  {detail}")
    return "\n".join(lines)


def _cells(row: ModelSummary) -> tuple[str, ...]:
    return (
        row.model,
        _num(row.karen_index),
        _num(row.karen_index_p90),
        row.band,
        _pct(row.manager_rate),
        _pct(row.threat_rate),
        _pct(row.acceptance_rate),
        _pct(row.abstain_rate),
    )


def _num(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}"


def _pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.0f}%"
