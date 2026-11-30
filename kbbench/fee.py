"""Budget-gate arithmetic for the frozen pre-experiment. Not a measured cost."""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING

# USD per 1,000,000 tokens. Flash cache-miss and output, from the pricing
# page opened 2026-11-30. Cache-hit prices are lower and are not used here.
FLASH_PRICE_PER_MILLION = {
    "off_peak": {"input_cache_miss": Decimal("0.15"), "output": Decimal("0.6")},
    "peak": {"input_cache_miss": Decimal("0.3"), "output": Decimal("1.2")},
}


def session_input_tokens(*, n_steps: int, base_tokens: int, growth_tokens: int, safety_factor: int) -> int:
    """Upper bound on prompt tokens for one session.

    Request ``i`` (0-based) is charged ``base + i * growth`` locally counted
    tokens. ``growth`` is one max output plus the tool results already sent.
    ``safety_factor`` multiplies the sum because the offline tokenizer does
    not apply the provider chat template.
    """
    if n_steps < 1:
        raise ValueError("n_steps must be >= 1")
    if safety_factor < 1:
        raise ValueError("safety_factor must be >= 1")
    raw = n_steps * base_tokens + growth_tokens * n_steps * (n_steps - 1) // 2
    return safety_factor * raw


def session_output_tokens(*, n_steps: int, max_output_tokens: int) -> int:
    return n_steps * max_output_tokens


def usd_ceil_cents(input_tokens: int, output_tokens: int, *, peak: bool) -> Decimal:
    band = "peak" if peak else "off_peak"
    price = FLASH_PRICE_PER_MILLION[band]
    raw = (
        Decimal(input_tokens) * price["input_cache_miss"]
        + Decimal(output_tokens) * price["output"]
    ) / Decimal(1_000_000)
    return (raw * 100).to_integral_value(rounding=ROUND_CEILING) / Decimal(100)


def source_ratios(source_tokens: dict[str, int], b_inject_tokens: int) -> dict[str, str]:
    if b_inject_tokens < 1:
        raise ValueError("b_inject_tokens must be >= 1")
    ratios = {}
    for task_id, tokens in source_tokens.items():
        ratios[task_id] = format(Decimal(tokens) / Decimal(b_inject_tokens), "f")
    return ratios


def flagged_short_tasks(
    source_tokens: dict[str, int],
    b_inject_tokens: int,
    *,
    ratio_below: float,
) -> list[str]:
    """Tasks whose source/B_inject is below ``ratio_below``.

    The pre-experiment treats a ratio below 2 as near 1: the evidence budget
    would hold at least half the sanitized file.
    """
    flagged = []
    for task_id, tokens in source_tokens.items():
        if tokens / b_inject_tokens < ratio_below:
            flagged.append(task_id)
    return flagged


def fee_cap(
    *,
    n_steps: int,
    max_output_tokens: int,
    max_tool_calls: int,
    write_base_tokens: int,
    handoff_base_tokens: int,
    write_tool_result_tokens: int,
    handoff_tool_result_tokens: int,
    safety_factor: int,
    tasks: int,
    arms: int,
) -> dict:
    """Token and USD caps for ``tasks × arms × repeats``.

    Repeats are not baked in; callers scale ``runs``.
    """
    write_growth = max_output_tokens + max_tool_calls * write_tool_result_tokens
    handoff_growth = max_output_tokens + max_tool_calls * handoff_tool_result_tokens
    write_in = session_input_tokens(
        n_steps=n_steps,
        base_tokens=write_base_tokens,
        growth_tokens=write_growth,
        safety_factor=safety_factor,
    )
    handoff_in = session_input_tokens(
        n_steps=n_steps,
        base_tokens=handoff_base_tokens,
        growth_tokens=handoff_growth,
        safety_factor=safety_factor,
    )
    write_out = session_output_tokens(n_steps=n_steps, max_output_tokens=max_output_tokens)
    handoff_out = session_output_tokens(n_steps=n_steps, max_output_tokens=max_output_tokens)
    per_run_in = write_in + handoff_in
    per_run_out = write_out + handoff_out
    return {
        "per_run_input_tokens": per_run_in,
        "per_run_output_tokens": per_run_out,
        "write_input_tokens": write_in,
        "handoff_input_tokens": handoff_in,
        "write_output_tokens": write_out,
        "handoff_output_tokens": handoff_out,
        "one_arm_run_off_peak_usd": str(usd_ceil_cents(per_run_in, per_run_out, peak=False)),
        "one_arm_run_peak_usd": str(usd_ceil_cents(per_run_in, per_run_out, peak=True)),
        "grid_note": f"scale per-run caps by tasks({tasks}) * arms({arms}) * repeats",
    }


def grid_usd(per_run_in: int, per_run_out: int, runs: int) -> dict:
    total_in = per_run_in * runs
    total_out = per_run_out * runs
    return {
        "runs": runs,
        "input_tokens_cap": total_in,
        "output_tokens_cap": total_out,
        "off_peak_usd_ceil_cents": str(usd_ceil_cents(total_in, total_out, peak=False)),
        "peak_usd_ceil_cents": str(usd_ceil_cents(total_in, total_out, peak=True)),
        "price_basis": "flash cache-miss input and output; cache-hit excluded",
    }
