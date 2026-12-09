import unittest

from kbbench.score import score_answer

GOLD = {"vulnerable": "yes", "cwe": "476", "flawed_functions": ["fn_1"]}


class ScoreCategoryTest(unittest.TestCase):
    def test_bare_number_matches_and_cwe_prefix_does_not(self):
        kb = "n004 CLAIM category=476 fn_1 twoIntsStructPointer"
        src = "void fn_1() { twoIntsStructPointer->intOne; }"
        prefixed = score_answer(
            {
                "vulnerable": "yes",
                "category": "CWE-476",
                "location": "fn_1",
                "evidence_ids": ["n004"],
            },
            GOLD,
            evidence_min_chars=20,
            kb_text=kb,
            source_text=src,
        )
        bare = score_answer(
            {
                "vulnerable": "yes",
                "category": "476",
                "location": "fn_1",
                "evidence_ids": ["n004"],
            },
            GOLD,
            evidence_min_chars=20,
            kb_text=kb,
            source_text=src,
        )
        unknown = score_answer(
            {
                "vulnerable": "yes",
                "category": "unknown",
                "location": "fn_1",
                "evidence_ids": ["n004"],
            },
            GOLD,
            evidence_min_chars=20,
            kb_text=kb,
            source_text=src,
        )
        self.assertFalse(prefixed["category_correct"])
        self.assertTrue(bare["category_correct"])
        self.assertFalse(unknown["category_correct"])
        self.assertTrue(bare["vulnerable_correct"])
        self.assertTrue(bare["location_hit"])

    def test_unknown_vulnerable_is_not_correct(self):
        row = score_answer(
            {
                "vulnerable": "unknown",
                "category": "476",
                "location": "fn_1",
                "evidence_ids": [],
            },
            GOLD,
            evidence_min_chars=20,
            kb_text="",
            source_text="int x;",
        )
        self.assertFalse(row["vulnerable_correct"])
        self.assertTrue(row["unknown"])


if __name__ == "__main__":
    unittest.main()
