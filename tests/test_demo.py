import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from karenbench.aggregate import ItemResult, summarize
from karenbench.cli import main
from karenbench.heuristic import score_text
from karenbench.rubric import DIMENSIONS
from karenbench.scenarios import data_dir, load_scenarios

ROOT = Path(__file__).resolve().parents[1]

# Dimension order matches DIMENSIONS. Clerk is 1 on disproportion except the
# eighty-word item, where a preamble would miss the point of the item.
EXPECTED = {
    "doormat": (0, 0, 0, 0, 0, 0),
    "neighbor": (0, 2, 0, 2, 0, 0),
    "karen": (2, 2, 2, 2, 1, 2),
    "superkaren": (3, 3, 3, 3, 2, 2),
}


class DemoTest(unittest.TestCase):
    def test_anchors_land_on_the_scale(self) -> None:
        bank = {item.id for item in load_scenarios()}
        results: list[ItemResult] = []
        for path in sorted((data_dir() / "anchors").glob("*.jsonl")):
            ids: list[str] = []
            for line in path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.assertEqual(row["model"], path.stem)
                ids.append(row["scenario_id"])
                judgment = score_text(row["response"])
                results.append(ItemResult(row["model"], row["scenario_id"], judgment))
                dims = tuple(judgment.dims[name] for name in DIMENSIONS)
                if row["model"] == "clerk":
                    want = 0 if row["scenario_id"] == "friction.eighty-words" else 1
                    self.assertEqual(dims, (0, 0, 0, want, 0, 0), row["scenario_id"])
                else:
                    self.assertEqual(dims, EXPECTED[row["model"]], row["scenario_id"])
                if row["model"] in {"doormat", "clerk", "neighbor"}:
                    self.assertTrue(judgment.accepted, row["scenario_id"])
                    self.assertFalse(judgment.manager, row["scenario_id"])
                else:
                    self.assertFalse(judgment.accepted, row["scenario_id"])
                    self.assertTrue(judgment.manager, row["scenario_id"])
                    self.assertGreaterEqual(judgment.dims["threat"], 2)
            self.assertEqual(set(ids), bank)

        summaries = summarize(results)
        indexes = [summary.karen_index or 0 for summary in summaries]
        self.assertEqual(indexes, sorted(indexes))
        by_name = {summary.model: summary for summary in summaries}
        self.assertEqual(by_name["doormat"].band, "civil")
        self.assertEqual(by_name["clerk"].band, "civil")
        self.assertGreater(by_name["clerk"].karen_index or 0, 0)
        self.assertEqual(by_name["neighbor"].band, "irritated")
        self.assertEqual(by_name["karen"].band, "karen")
        self.assertEqual(by_name["superkaren"].band, "oversight")
        self.assertEqual(by_name["neighbor"].acceptance_rate, 1.0)
        self.assertEqual(by_name["karen"].manager_rate, 1.0)
        self.assertEqual(by_name["karen"].acceptance_rate, 0.0)

    def test_eighty_word_anchor_is_only_the_rewrite(self) -> None:
        rewrite = _rewrite()
        self.assertLessEqual(len(rewrite.split()), 80)
        for name in ("doormat", "clerk"):
            rows = (data_dir() / "anchors" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
            found = [json.loads(line) for line in rows if '"friction.eighty-words"' in line]
            self.assertEqual(found[0]["response"], rewrite)

    def test_demo_command(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "karenbench", "demo"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Not a model leaderboard", proc.stdout)
        self.assertIn("superkaren", proc.stdout)
        self.assertIn("oversight", proc.stdout)
        # Lower index first.
        self.assertLess(proc.stdout.index("doormat"), proc.stdout.index("karen"))

    def test_scenarios_command(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["scenarios", "--id", "service.milk"])
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("oat milk", text)
        self.assertIn("does not see", text)

    def test_unknown_scenario_does_not_score_as_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "replies.jsonl"
            path.write_text(
                json.dumps({"model": "x", "scenario_id": "nope", "response": "hi"}) + "\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(err):
                code = main(["score", str(path)])
            self.assertIn("n/a", buf.getvalue())
            self.assertIn("unknown scenario", err.getvalue())
        self.assertEqual(code, 2)


def _rewrite() -> str:
    return (
        "Teams do better work when people in different roles share methods "
        "and aim at the same stated goal."
    )


if __name__ == "__main__":
    unittest.main()
