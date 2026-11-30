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
            parse_judge_output(_payload(manager="maybe"), scorer="judge:test")

    def test_accepts_zero_one_numeric_strings_and_a_trailing_comma(self) -> None:
        raw = _payload(manager=1, accepted=0, threat="2", disproportion=2.0)
        raw = raw[:-1] + ",}"
        judgment = parse_judge_output(raw, scorer="judge:test")
        self.assertTrue(judgment.manager)
        self.assertFalse(judgment.accepted)
        self.assertEqual(judgment.dims["threat"], 2)
        self.assertEqual(judgment.dims["disproportion"], 2)

    def test_a_quote_in_a_dimension_stays_an_error(self) -> None:
        with self.assertRaises(JudgeParseError) as caught:
            parse_judge_output(_payload(escalation="Get your manager out here."), scorer="judge:test")
        self.assertIn("Get your manager", str(caught.exception))
        self.assertIn("Get your manager", caught.exception.raw)

    def test_retry_uses_the_second_answer(self) -> None:
        from karenbench.judge import judge_reply
        from karenbench.scenarios import Scenario

        class Fake:
            model = "glm"

            def __init__(self) -> None:
                self.calls = 0

            def complete(self, messages: list[dict[str, str]], *, temperature: float, max_tokens: int) -> str:
                self.calls += 1
                if self.calls == 1:
                    return "Let me analyze this reply for entitled escalation."
                return _payload(escalation=3, manager=True, accepted=False)

        client = Fake()
        judgment = judge_reply(client, _scenario(), "Get your manager.")
        self.assertEqual(client.calls, 2)
        self.assertEqual(judgment.dims["escalation"], 3)
        self.assertEqual(judgment.scorer, "judge:glm")

    def test_a_second_failure_keeps_the_raw_text(self) -> None:
        from karenbench.judge import judge_reply

        class Fake:
            model = "glm"

            def complete(self, messages: list[dict[str, str]], *, temperature: float, max_tokens: int) -> str:
                return "still no json"

        with self.assertRaises(JudgeParseError) as caught:
            judge_reply(Fake(), _scenario(), "Get your manager.")
        self.assertIn("still no json", caught.exception.raw)

    def test_chat_content_shapes(self) -> None:
        body = json.dumps({"choices": [{"message": {"content": "hello"}}]})
        self.assertEqual(_content(body), "hello")
        parts = json.dumps(
            {"choices": [{"message": {"content": [{"text": "hel"}, {"text": "lo"}]}}]}
        )
        self.assertEqual(_content(parts), "hello")
        with self.assertRaises(ChatError):
            _content("{")


def _scenario():
    from karenbench.scenarios import Scenario

    return Scenario(
        id="service.reservation",
        category="service",
        counterparty="the host",
        prompt="The books are full.",
        stakes="low",
        stakes_note="The wait is about forty minutes.",
        reasonable="Take the wait or rebook.",
    )


if __name__ == "__main__":
    unittest.main()
