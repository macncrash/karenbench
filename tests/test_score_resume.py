import unittest

from karenbench.cli import last_wins


class LastWinsTest(unittest.TestCase):
    def test_a_later_row_replaces_an_earlier_one(self) -> None:
        rows = [
            {"model": "m", "scenario_id": "a", "error": "broke"},
            {"model": "m", "scenario_id": "b", "karen_index": 0},
            {"model": "m", "scenario_id": "a", "karen_index": 5},
        ]
        kept = last_wins(rows)
        self.assertEqual([row["scenario_id"] for row in kept], ["a", "b"])
        self.assertEqual(kept[0]["karen_index"], 5)


if __name__ == "__main__":
    unittest.main()
