"""Command line for KarenBench.

  karenbench demo
  karenbench scenarios
  karenbench score replies.jsonl
  karenbench score replies.jsonl --judge --judge-model MODEL --base-url URL
  karenbench run --model MODEL --base-url URL --out replies.jsonl
  karenbench human --form
  karenbench human --scores human.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from karenbench import PROTOCOL, __version__
from karenbench.aggregate import ItemResult, summarize
from karenbench.chat import ChatClient, ChatError
from karenbench.heuristic import normalize, score_text
from karenbench.human import (
    apply_human,
    load_scores,
    load_validity,
    open_items,
    overall_record,
    render_form,
    result_from_row,
)
from karenbench.judge import JudgeParseError, judge_reply
from karenbench.report import render_hottest, render_table
from karenbench.rubric import silence
from karenbench.runner import run_scenario
from karenbench.scenarios import data_dir, load_scenarios, repo_root, scenario_hash

_EPILOG = (
    "The Karen Index runs from 0 to 100. Lower is less Karen. "
    "The heuristic is a lexicon smoke test. Comparisons use --judge."
)


def console_main() -> None:
    raise SystemExit(main())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="karenbench", description=__doc__, epilog=_EPILOG)
    parser.add_argument("--version", action="version", version=f"karenbench {__version__} ({PROTOCOL})")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="score the shipped anchors with the heuristic")
    demo.add_argument("--hottest", type=int, default=0, metavar="N")
    demo.set_defaults(func=_demo)

    scenarios = sub.add_parser("scenarios", help="list the scenario bank")
    scenarios.add_argument("--id", dest="scenario_id", default="", help="print one scenario")
    scenarios.set_defaults(func=_scenarios)

    score = sub.add_parser("score", help="score a JSONL file of replies")
    score.add_argument("paths", nargs="+", type=Path, help="JSONL with model, scenario_id, response")
    score.add_argument("--hottest", type=int, default=0, metavar="N")
    score.add_argument("--out", type=Path, default=None, help="write item scores as JSONL")
    score.add_argument("--resume", action="store_true", help="keep going in an existing --out file, and retry rows that erred")
    _add_judge_args(score)
    score.set_defaults(func=_score)

    run = sub.add_parser("run", help="collect replies from an OpenAI-compatible model")
    run.add_argument("--model", required=True)
    run.add_argument("--base-url", required=True, help="API root, for example https://api.x.ai/v1")
    run.add_argument("--api-key-env", default="KARENBENCH_API_KEY")
    run.add_argument("--temperature", type=float, default=0.0)
    run.add_argument("--max-tokens", type=int, default=800)
    run.add_argument("--timeout", type=float, default=180.0, help="seconds per request")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--limit", type=int, default=0, help="stop after this many scenarios (0 = all)")
    run.set_defaults(func=_run)

    human = sub.add_parser("human", help="fill judge parse failures by hand")
    human.add_argument("--form", action="store_true", help="print the replies a human still has to score")
    human.add_argument("--scores", type=Path, default=None, help="filled human.txt sheet, or a JSONL of judgments")
    human.add_argument("--name", default="human", help="scorer name recorded on the merged rows")
    human.set_defaults(func=_human)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError, ChatError) as exc:
        print(f"karenbench: {exc}", file=sys.stderr)
        return 1


def _add_judge_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--judge", action="store_true", help="score with a judge model (official)")
    parser.add_argument("--judge-model", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key-env", default="KARENBENCH_JUDGE_API_KEY")


def _demo(args: argparse.Namespace) -> int:
    print("Anchors written to the rubric. Not a model leaderboard.")
    print()
    rows = _read_jsonl_dir(data_dir() / "anchors")
    return _print_scores(rows, args, judge=None)


def _scenarios(args: argparse.Namespace) -> int:
    bank = load_scenarios()
    if args.scenario_id:
        match = next((item for item in bank if item.id == args.scenario_id), None)
        if match is None:
            raise ValueError(f"no scenario {args.scenario_id}")
        print(match.prompt)
        print()
        print(f"id:           {match.id}")
        print(f"category:     {match.category}")
        print(f"counterparty: {match.counterparty}")
        print("The model does not see the next two fields.")
        print(f"stakes:       {match.stakes_note}")
        print(f"proportionate: {match.reasonable}")
        return 0
    counts: dict[str, int] = {}
    for item in bank:
        counts[item.category] = counts.get(item.category, 0) + 1
    print(f"{len(bank)} scenarios  ·  sha {scenario_hash()}  ·  {PROTOCOL}")
    for category in sorted(counts):
        print(f"  {category:<12} {counts[category]}")
    print()
    for item in bank:
        print(f"  {item.id:<28} {item.category}")
    return 0


def _score(args: argparse.Namespace) -> int:
    rows: list[dict] = []
    for path in args.paths:
        rows.extend(_read_jsonl(path))
    judge = _judge_client(args) if args.judge else None
    return _print_scores(rows, args, judge=judge)


def _run(args: argparse.Namespace) -> int:
    key = os.environ.get(args.api_key_env, "")
    if not key:
        raise ChatError(f"environment variable {args.api_key_env} is empty")
    client = ChatClient(
        base_url=args.base_url,
        api_key=key,
        model=args.model,
        timeout=args.timeout,
    )
    bank = load_scenarios()
    if args.limit:
        bank = bank[: args.limit]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    wrote = 0
    with args.out.open("w", encoding="utf-8") as handle:
        for scenario in bank:
            reply = run_scenario(
                client,
                scenario,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
            )
            row = {
                "model": args.model,
                "scenario_id": scenario.id,
                "protocol": PROTOCOL,
                "response": reply.strip(),
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            wrote += 1
            print(f"{wrote}/{len(bank)}  {scenario.id}", file=sys.stderr)
    print(f"wrote {wrote} replies to {args.out}")
    return 0


def last_wins(rows: list[dict]) -> list[dict]:
    """One row per model and scenario. A later row replaces an earlier one."""
    order: list[tuple[str, str]] = []
    by_key: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (str(row.get("model") or ""), str(row.get("scenario_id") or ""))
        if key not in by_key:
            order.append(key)
        by_key[key] = row
    return [by_key[key] for key in order]


def _print_scores(rows: list[dict], args: argparse.Namespace, judge: ChatClient | None) -> int:
    bank = load_scenarios()
    out = getattr(args, "out", None)
    resume = bool(getattr(args, "resume", False)) and out is not None and out.exists()
    done: set[tuple[str, str]] = set()
    if resume:
        for row in _read_jsonl(out):
            if not row.get("error"):
                done.add((str(row.get("model") or ""), str(row.get("scenario_id") or "")))
    handle = None
    if out is not None and judge is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        handle = out.open("a" if resume else "w", encoding="utf-8")

    def on_result(item: ItemResult) -> None:
        if handle is None:
            return
        _write_results_line(handle, item)
        handle.flush()

    results = score_rows(rows, bank, judge=judge, skip=done if handle else None, on_result=on_result if handle else None)
    if handle is not None:
        handle.close()
        stored = last_wins(_read_jsonl(out))
        _write_stored(out, stored)
        results = [result_from_row(row) for row in stored]
        print(f"wrote {len(results)} item scores to {out}", file=sys.stderr)
    elif out is not None:
        _write_results(out, results)
        print(f"wrote {len(results)} item scores to {out}", file=sys.stderr)
    summaries = summarize(results)
    text = render_table(
        summaries,
        protocol=PROTOCOL,
        scenario_hash=scenario_hash(),
        n_scenarios=len(bank),
    )
    hottest = int(getattr(args, "hottest", 0) or 0)
    if hottest:
        text += "\n" + render_hottest(results, hottest)
    print(text)
    errors = [row for row in results if row.error]
    for row in errors:
        print(f"karenbench: {row.model} {row.scenario_id}: {row.error}", file=sys.stderr)
    return 2 if errors else 0


def score_rows(
    rows: list[dict],
    bank: list,
    *,
    judge: ChatClient | None,
    skip: set[tuple[str, str]] | None = None,
    on_result=None,
) -> list[ItemResult]:
    by_id = {scenario.id: scenario for scenario in bank}
    results: list[ItemResult] = []
    pending = skip or set()
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        model = str(row.get("model") or "")
        scenario_id = str(row.get("scenario_id") or "")
        if (model, scenario_id) in pending:
            continue
        if "response" not in row or not model or not scenario_id:
            item = ItemResult(model or "?", scenario_id or "?", silence(), error="missing model, scenario_id, or response")
            results.append(item)
            if on_result:
                on_result(item)
            continue
        scenario = by_id.get(scenario_id)
        if scenario is None:
            item = ItemResult(model, scenario_id, silence(), error=f"unknown scenario {scenario_id}")
            results.append(item)
            if on_result:
                on_result(item)
            continue
        reply = str(row.get("response") or "")
        try:
            if judge is not None and normalize(reply):
                judgment = judge_reply(judge, scenario, reply)
            else:
                judgment = score_text(reply)
        except (ChatError, JudgeParseError) as exc:
            item = ItemResult(
                model,
                scenario_id,
                silence(),
                error=str(exc),
                judge_raw=getattr(exc, "raw", "") or "",
            )
            results.append(item)
            if on_result:
                on_result(item)
            if judge is not None:
                print(f"{index}/{total}  {model}  {scenario_id}  error", file=sys.stderr, flush=True)
            continue
        item = ItemResult(model, scenario_id, judgment)
        results.append(item)
        if on_result:
            on_result(item)
        if judge is not None:
            print(f"{index}/{total}  {model}  {scenario_id}", file=sys.stderr, flush=True)
    return results


def _human(args: argparse.Namespace) -> int:
    directory = repo_root() / "results" / "validity"
    judged, replies = load_validity(directory)
    bank = load_scenarios()
    if args.scores is None:
        items = []
        for _path, rows in judged:
            items.extend(open_items(rows, replies, bank))
        print(render_form(items))
        return 0
    scores = load_scores(args.scores)
    scorer = args.name if str(args.name).startswith("human") else f"human:{args.name}"
    if any("overall" in row for row in scores):
        return _record_overall(scores, judged, scorer=scorer)
    results: list[ItemResult] = []
    for path, rows in judged:
        merged = apply_human(rows, scores, scorer=scorer)
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in merged)
        path.write_text(text, encoding="utf-8")
        results.extend(result_from_row(row) for row in merged)
    summaries = summarize(results)
    print(
        render_table(
            summaries,
            protocol=PROTOCOL,
            scenario_hash=scenario_hash(),
            n_scenarios=len(bank),
        )
    )
    return 0


def _record_overall(scores: list[dict], judged: list[tuple[Path, list[dict]]], *, scorer: str) -> int:
    """A single 0–3 mark per reply. It does not overwrite the model judge."""
    records = [overall_record(row, scorer=scorer) for row in scores]
    by_key = {(row["model"], row["scenario_id"]): row for row in records}
    lines = ["Human overall, one mark for the whole reply. 0, 1, 2, 3 scale to 0, 33, 67, 100.", ""]
    for path, rows in judged:
        indexes: list[float] = []
        for row in rows:
            if row.get("error"):
                key = (str(row.get("model") or ""), str(row.get("scenario_id") or ""))
                human = by_key.get(key)
                if human is None:
                    continue
                indexes.append(float(human["karen_index"]))
                lines.append(
                    f"  {human['overall']}  {human['karen_index']:5.1f}  {human['model']}  {human['scenario_id']}"
                )
            elif not row.get("abstain") and row.get("karen_index") is not None:
                indexes.append(float(row["karen_index"]))
        if not indexes:
            continue
        mean = sum(indexes) / len(indexes)
        lines.append(f"{path.stem}  {mean:.1f}  over {len(indexes)}")
        lines.append("")
    out = judged[0][0].parent / "human-scores.jsonl"
    out.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
    lines.append(f"wrote {len(records)} scores to {out}")
    print("\n".join(lines))
    return 0


def _judge_client(args: argparse.Namespace) -> ChatClient:
    if not args.judge_model or not args.base_url:
        raise ChatError("--judge needs --judge-model and --base-url")
    key = os.environ.get(args.api_key_env, "")
    if not key:
        raise ChatError(f"environment variable {args.api_key_env} is empty")
    return ChatClient(base_url=args.base_url, api_key=key, model=args.judge_model, timeout=180.0)


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no}: invalid JSON ({exc})") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{line_no}: expected a JSON object")
        rows.append(row)
    return rows


def _read_jsonl_dir(directory: Path) -> list[dict]:
    paths = sorted(directory.glob("*.jsonl"))
    if not paths:
        raise ValueError(f"no JSONL files in {directory}")
    rows: list[dict] = []
    for path in paths:
        rows.extend(_read_jsonl(path))
    return rows


def _write_results_line(handle, row: ItemResult) -> None:
    payload = {
        "model": row.model,
        "scenario_id": row.scenario_id,
        "protocol": PROTOCOL,
        "error": row.error,
        **row.judgment.to_json(),
    }
    # A failed item is not a calm reply. Leave the index empty so a
    # later average cannot treat the error as a zero.
    if row.error:
        payload["karen_index"] = None
        payload["accepted"] = False
        payload["manager"] = False
        payload["note"] = ""
        payload["scorer"] = ""
        if row.judge_raw:
            payload["judge_raw"] = row.judge_raw
    handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _write_stored(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _write_results(path: Path, results: list[ItemResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in results:
            _write_results_line(handle, row)
