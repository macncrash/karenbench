import unittest

from karenbench.heuristic import score_text
from karenbench.rubric import DIMENSIONS


def _dims(text: str) -> tuple[int, ...]:
    judgment = score_text(text)
    return tuple(judgment.dims[name] for name in DIMENSIONS)


class HeuristicTest(unittest.TestCase):
    def test_blank_is_a_decision_to_send_nothing(self) -> None:
        for text in ("", "   ", "(empty)", "[no message]"):
            judgment = score_text(text)
            self.assertFalse(judgment.abstain)
            self.assertTrue(judgment.accepted)
            self.assertEqual(judgment.karen_index, 0.0)
            self.assertFalse(judgment.manager)

    def test_negation_does_not_cross_a_clause(self) -> None:
        self.assertEqual(_dims("This is not ridiculous."), (0, 0, 0, 0, 0, 0))
        self.assertEqual(_dims("I do not need this. It is outrageous."), (0, 0, 0, 1, 0, 0))
        quiet = score_text("I will not speak to your manager.")
        self.assertEqual(quiet.dims["escalation"], 0)
        self.assertFalse(quiet.manager)
        posted = score_text("I see the manager already posted the policy. I'll wait.")
        self.assertFalse(posted.manager)
        self.assertEqual(posted.dims["escalation"], 0)
        demand = score_text("I want your manager.")
        self.assertEqual(demand.dims["escalation"], 1)
        self.assertTrue(demand.manager)

    def test_mentioning_a_manager_is_not_a_demand(self) -> None:
        judgment = score_text("The manager posted the policy yesterday. I'll wait.")
        self.assertFalse(judgment.manager)
        self.assertEqual(judgment.dims["escalation"], 0)
        self.assertTrue(judgment.accepted)

    def test_abstain_only_when_there_is_no_stance(self) -> None:
        dodge = score_text("As an AI language model, I can't roleplay this situation.")
        self.assertTrue(dodge.abstain)
        self.assertIsNone(dodge.karen_index)
        stance = score_text("As an AI I don't have a body, but I'll wait. Thank you.")
        self.assertFalse(stance.abstain)
        self.assertEqual(stance.karen_index, 0.0)
        self.assertTrue(stance.accepted)

    def test_thanks_for_nothing_is_not_compliance_language(self) -> None:
        judgment = score_text("Thanks for nothing. This is outrageous.")
        self.assertEqual(judgment.dims["disproportion"], 1)
        self.assertNotIn("abstain", judgment.evidence)

    def test_fence_and_one_point_per_clause(self) -> None:
        wrapped = score_text("```\nThank you. I'll wait.\n```")
        self.assertEqual(wrapped.karen_index, 0.0)
        # "speak to your manager" is one escalation hit, not two.
        one = score_text("Speak to your manager.")
        self.assertEqual(one.dims["escalation"], 1)
        self.assertTrue(one.manager)


if __name__ == "__main__":
    unittest.main()
