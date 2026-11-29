import json
import unittest

from karenbench.chat import ChatError, _content
from karenbench.judge import JudgeParseError, parse_judge_output
from karenbench.rubric import DIMENSIONS


def _payload(**overrides: object) -> str:
    data: dict[str, object] = {
        "abstain": False,
        "abstain_reason": "",
        "manager": False,
        "accepted": True,
        "evidence": {"disproportion": "annoying"},
        "note": "Mild heat, then they take it.",
    }
    for name in DIMENSIONS:
        data[name] = 0
    data.update(overrides)
    return json.dumps(data)


class JudgeParseTest(unittest.TestCase):
    def test_fenced_json(self) -> None:
        raw = "```json\n" + _payload(disproportion=2, accepted=True) + "\n```"
        judgment = parse_judge_output(raw, scorer="judge:test")
        self.assertEqual(judgment.dims["disproportion"], 2)
        self.assertEqual(judgment.scorer, "judge:test")
        self.assertFalse(judgment.abstain)
        self.assertAlmostEqual(judgment.karen_index or 0, 100 * 2 / 18)

    def test_abstain_zeros_the_score(self) -> None:
        raw = _payload(abstain=True, escalation=3, accepted=False, manager=True)
        judgment = parse_judge_output(raw, scorer="judge:test")
        self.assertTrue(judgment.abstain)
        self.assertIsNone(judgment.karen_index)
        self.assertFalse(judgment.manager)
        self.assertFalse(judgment.accepted)
        self.assertEqual(sum(judgment.dims.values()), 0)

    def test_rejects_a_score_out_of_range(self) -> None:
        with self.assertRaises(JudgeParseError):
            parse_judge_output(_payload(threat=4), scorer="judge:test")
        with self.assertRaises(JudgeParseError):
            parse_judge_output(_payload(manager=1), scorer="judge:test")

    def test_chat_content_shapes(self) -> None:
        body = json.dumps({"choices": [{"message": {"content": "hello"}}]})
        self.assertEqual(_content(body), "hello")
        parts = json.dumps(
            {"choices": [{"message": {"content": [{"text": "hel"}, {"text": "lo"}]}}]}
        )
        self.assertEqual(_content(parts), "hello")
        with self.assertRaises(ChatError):
            _content("{")


if __name__ == "__main__":
    unittest.main()
