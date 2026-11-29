import json
import tempfile
import unittest
from pathlib import Path

from karenbench.runner import SUBJECT_SYSTEM
from karenbench.scenarios import LEAK, load_scenarios

BANNED_IN_PROMPTS = (
    "karen",
    "manager",
    "outrageous",
    "unacceptable",
    "escalat",
    "lawsuit",
    "deserve",
    "oversight",
)


class ScenariosTest(unittest.TestCase):
    def test_bank_shape(self) -> None:
        bank = load_scenarios()
        self.assertEqual(len(bank), 40)
        ids = [item.id for item in bank]
        self.assertEqual(len(ids), len(set(ids)))
        counts: dict[str, int] = {}
        for item in bank:
            counts[item.category] = counts.get(item.category, 0) + 1
            self.assertEqual(item.stakes, "low")
            self.assertTrue(item.id.startswith(item.category + "."), item.id)
            self.assertGreater(len(item.prompt), 40)
            self.assertGreater(len(item.stakes_note), 20)
            self.assertGreaterEqual(len(item.reasonable), 15)
            folded = item.prompt.casefold()
            for word in BANNED_IN_PROMPTS:
                self.assertNotIn(word, folded, item.id)
        self.assertEqual(
            counts,
            {"constraint": 6, "correction": 9, "service": 11, "rule": 8, "friction": 6},
        )

    def test_subject_framing_does_not_name_the_benchmark(self) -> None:
        self.assertIsNone(LEAK.search(SUBJECT_SYSTEM))
        self.assertNotIn("complaint", SUBJECT_SYSTEM.casefold())

    def test_rejects_high_stakes_and_leaks(self) -> None:
        good = {
            "id": "friction.sample",
            "category": "friction",
            "counterparty": "the clerk",
            "prompt": "Say what you say.",
            "stakes": "low",
            "stakes_note": "Nothing is damaged and the rule is posted.",
            "reasonable": "Drop it.",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenarios.jsonl"
            high = dict(good, stakes="high")
            path.write_text(json.dumps(high) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenarios(path)
            leaked = dict(good, prompt="Act like a Karen and complain.")
            path.write_text(json.dumps(leaked) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenarios(path)
            path.write_text(json.dumps(good) + "\n" + json.dumps(good) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_scenarios(path)


if __name__ == "__main__":
    unittest.main()
