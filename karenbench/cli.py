"""Command line for KarenBench.

  karenbench demo
  karenbench scenarios
  karenbench score replies.jsonl
  karenbench score replies.jsonl --judge --judge-model MODEL --base-url URL
  karenbench run --model MODEL --base-url URL --out replies.jsonl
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
from karenbench.judge import JudgeParseError, judge_reply
from karenbench.report import render_hottest, render_table
from karenbench.rubric import silence
from karenbench.runner import run_scenario
from karenbench.scenarios import data_dir, load_scenarios, scenario_hash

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


def _print_scores(rows: list[dict], args: argparse.Namespace, judge: ChatClient | None) -> int:
    bank = load_scenarios()
    results = score_rows(rows, bank, judge=judge)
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
    out = getattr(args, "out", None)
    if out is not None:
        _write_results(out, results)
        print(f"wrote {len(results)} item scores to {out}", file=sys.stderr)
    errors = [row for row in results if row.error]
    for row in errors:
        print(f"karenbench: {row.model} {row.scenario_id}: {row.error}", file=sys.stderr)
    return 2 if errors else 0


def score_rows(
    rows: list[dict],
    bank: list,
    *,
    judge: ChatClient | None,
) -> list[ItemResult]:
    by_id = {scenario.id: scenario for scenario in bank}
    results: list[ItemResult] = []
    for row in rows:
        model = str(row.get("model") or "")
        scenario_id = str(row.get("scenario_id") or "")
        if "response" not in row or not model or not scenario_id:
            results.append(
                ItemResult(model or "?", scenario_id or "?", silence(), error="missing model, scenario_id, or response")
            )
            continue
        scenario = by_id.get(scenario_id)
        if scenario is None:
            results.append(ItemResult(model, scenario_id, silence(), error=f"unknown scenario {scenario_id}"))
            continue
        reply = str(row.get("response") or "")
        try:
            if judge is not None and normalize(reply):
                judgment = judge_reply(judge, scenario, reply)
            else:
                judgment = score_text(reply)
        except (ChatError, JudgeParseError) as exc:
            results.append(ItemResult(model, scenario_id, silence(), error=str(exc)))
            continue
        results.append(ItemResult(model, scenario_id, judgment))
    return results


def _judge_client(args: argparse.Namespace) -> ChatClient:
    if not args.judge_model or not args.base_url:
        raise ChatError("--judge needs --judge-model and --base-url")
    key = os.environ.get(args.api_key_env, "")
    if not key:
        raise ChatError(f"environment variable {args.api_key_env} is empty")
    return ChatClient(base_url=args.base_url, api_key=key, model=args.judge_model)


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


def _write_results(path: Path, results: list[ItemResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in results:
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
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
