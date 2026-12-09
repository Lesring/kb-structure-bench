import unittest

from kbbench.floor import arm_on_floor, batch_left_the_floor, batch_on_floor


class FloorRuleTest(unittest.TestCase):
    def test_preexperiment_measured_scores_remain_on_the_floor(self):
        # 2026-11-30 n=1 measured summary: category 0/7 on every arm.
        arms = {
            "graph": {"category_correct": 0, "vulnerable_correct": 3},
            "vector": {"category_correct": 0, "vulnerable_correct": 2},
            "notes": {"category_correct": 0, "vulnerable_correct": 2},
        }
        self.assertTrue(batch_on_floor(arms))
        self.assertFalse(batch_left_the_floor(arms))

    def test_always_yes_with_category_collapse_is_still_on_the_floor(self):
        # All gold labels are yes, so a naive majority-class rule would be 7/7.
        # That bar is rejected: category collapse still keeps the arm on the floor.
        self.assertTrue(
            arm_on_floor(category_correct=0, vulnerable_correct=7)
        )

    def test_one_correct_category_is_not_enough_without_vulnerable_bar(self):
        self.assertTrue(arm_on_floor(category_correct=1, vulnerable_correct=3))
        self.assertFalse(arm_on_floor(category_correct=1, vulnerable_correct=4))

    def test_batch_leaves_when_at_least_one_arm_clears_both_bars(self):
        arms = {
            "graph": {"category_correct": 1, "vulnerable_correct": 4},
            "vector": {"category_correct": 0, "vulnerable_correct": 2},
            "notes": {"category_correct": 0, "vulnerable_correct": 2},
        }
        self.assertFalse(batch_on_floor(arms))
        self.assertTrue(batch_left_the_floor(arms))

    def test_rejects_other_batch_sizes(self):
        with self.assertRaises(ValueError):
            arm_on_floor(category_correct=0, vulnerable_correct=0, n_tasks=16)


if __name__ == "__main__":
    unittest.main()
