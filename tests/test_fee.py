import json
import unittest
from pathlib import Path

from kbbench.deepseek import prompt_base_tokens
from kbbench.fee import fee_cap, flagged_short_tasks, grid_usd, session_input_tokens, source_ratios
from kbbench.prompts import HANDOFF_INSTRUCTIONS, USER_HANDOFF, USER_WRITE, WRITE_INSTRUCTIONS
from kbbench.tokenizer import OfficialTokenizer, default_tokenizer_dir

ROOT = Path(__file__).resolve().parents[1]


class FeeTest(unittest.TestCase):
    def test_session_input_formula(self):
        # n=2, base=10, growth=5, safety=2 -> raw 20 + 5 = 25, times 2 = 50
        self.assertEqual(
            session_input_tokens(n_steps=2, base_tokens=10, growth_tokens=5, safety_factor=2),
            50,
        )

    def test_near_one_rule_uses_configured_sources(self):
        cfg = json.loads((ROOT / "config" / "v0.1.json").read_text(encoding="utf-8"))
        sources = {key: int(value) for key, value in cfg["source_tokens"].items()}
        b_inject = int(cfg["b_inject_tokens"])
        self.assertEqual(
            flagged_short_tasks(sources, b_inject, ratio_below=float(cfg["long_context_ratio_below"])),
            [],
        )
        ratios = source_ratios(sources, b_inject)
        self.assertEqual(ratios["t457"], "2.984375")
        self.assertEqual(ratios["t369"], "20.3125")

    def test_grid_uses_cache_miss_prices_only(self):
        per = fee_cap(
            n_steps=2,
            max_output_tokens=10,
            max_tool_calls=1,
            write_base_tokens=10,
            handoff_base_tokens=10,
            write_tool_result_tokens=5,
            handoff_tool_result_tokens=5,
            safety_factor=2,
            tasks=7,
            arms=3,
        )
        grid = grid_usd(per["per_run_input_tokens"], per["per_run_output_tokens"], 21)
        self.assertEqual(grid["runs"], 21)
        self.assertIn("cache-miss", grid["price_basis"])
        self.assertIn("cache-hit excluded", grid["price_basis"])


@unittest.skipUnless(
    (default_tokenizer_dir(ROOT / "data" / "tokenizers") / "tokenizer.json").is_file(),
    "official tokenizer zip is not installed",
)
class FrozenFeeSnapshotTest(unittest.TestCase):
    """Locks the budget-gate figures written in docs/status.md. Not a measured bill."""

    def test_prompt_bases_and_usd_caps(self):
        tok = OfficialTokenizer(default_tokenizer_dir(ROOT / "data" / "tokenizers"))
        write_base = prompt_base_tokens(
            tok, allow_files=True, user_text=USER_WRITE, system_text=WRITE_INSTRUCTIONS
        )
        handoff_base = prompt_base_tokens(
            tok, allow_files=False, user_text=USER_HANDOFF, system_text=HANDOFF_INSTRUCTIONS
        )
        self.assertEqual(write_base, 452)
        self.assertEqual(handoff_base, 337)
        per = fee_cap(
            n_steps=8,
            max_output_tokens=512,
            max_tool_calls=4,
            write_base_tokens=write_base,
            handoff_base_tokens=handoff_base,
            write_tool_result_tokens=1300 + 128,
            handoff_tool_result_tokens=64 + 128,
            safety_factor=2,
            tasks=7,
            arms=3,
        )
        one = grid_usd(per["per_run_input_tokens"], per["per_run_output_tokens"], 21)
        three = grid_usd(per["per_run_input_tokens"], per["per_run_output_tokens"], 63)
        self.assertEqual(one["off_peak_usd_ceil_cents"], "1.47")
        self.assertEqual(one["peak_usd_ceil_cents"], "2.94")
        self.assertEqual(three["off_peak_usd_ceil_cents"], "4.41")
        self.assertEqual(three["peak_usd_ceil_cents"], "8.81")


if __name__ == "__main__":
    unittest.main()
