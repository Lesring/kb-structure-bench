import unittest

from kbbench.prompts import HANDOFF_INSTRUCTIONS, WRITE_INSTRUCTIONS

# Gold CWE ids for this 7-task set, other than the format example 476.
_OTHER_GOLD_IDS = ("190", "369", "401", "415", "416", "457")


class PromptContractTest(unittest.TestCase):
    def test_write_and_handoff_require_bare_category_numbers(self):
        self.assertIn("CLAIM category=", WRITE_INSTRUCTIONS)
        self.assertIn("CLAIM category=476", WRITE_INSTRUCTIONS)
        self.assertIn("不要写成 CWE-476", WRITE_INSTRUCTIONS)
        self.assertIn("不要假设有一份类别清单", WRITE_INSTRUCTIONS)
        self.assertIn("纯数字", HANDOFF_INSTRUCTIONS)
        self.assertIn("476，不要写成 CWE-476", HANDOFF_INSTRUCTIONS)
        self.assertIn("不要假设有一份类别清单", HANDOFF_INSTRUCTIONS)

    def test_write_puts_claim_lines_before_the_narrative(self):
        self.assertIn("第一行只写 CLAIM vulnerable=yes 或 CLAIM vulnerable=no", WRITE_INSTRUCTIONS)
        self.assertIn("这三行之后才写说明", WRITE_INSTRUCTIONS)
        self.assertIn("行要短", WRITE_INSTRUCTIONS)
        self.assertIn("CLAIM location=", WRITE_INSTRUCTIONS)

    def test_handoff_is_told_to_continue_after_truncation(self):
        self.assertIn("截断", HANDOFF_INSTRUCTIONS)
        self.assertIn("kb_read", HANDOFF_INSTRUCTIONS)
        self.assertIn("kb_search", HANDOFF_INSTRUCTIONS)
        self.assertIn("你看不到源码", HANDOFF_INSTRUCTIONS)

    def test_prompts_do_not_inject_a_cwe_menu(self):
        blob = WRITE_INSTRUCTIONS + "\n" + HANDOFF_INSTRUCTIONS
        present = [cwe for cwe in _OTHER_GOLD_IDS if cwe in blob]
        self.assertEqual(
            present,
            [],
            "shared prompts must not list the batch CWE ids; 476 may appear only as a format example",
        )
        self.assertNotIn("190,369", blob.replace(" ", ""))
        self.assertNotIn("类别清单：", blob)


if __name__ == "__main__":
    unittest.main()
