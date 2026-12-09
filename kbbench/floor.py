"""Pre-registered floor rule for the 7-task yes-only confirmation run.

This is a protocol gate, not a paper result. The 2026-11-30 pre-experiment
had gold vulnerable=yes on every task, so a majority-class “always yes”
baseline of 7/7 is not used: that rule would make vulnerable accuracy
unable to leave the floor unless it was perfect.
"""

from __future__ import annotations

N_TASKS = 7
CATEGORY_CORRECT_MIN = 1
VULNERABLE_CORRECT_MIN = 4


def arm_on_floor(
    *,
    category_correct: int,
    vulnerable_correct: int,
    n_tasks: int = N_TASKS,
) -> bool:
    """Return True if one arm remains on the floor for this batch.

    An arm leaves the floor only if it has at least one scorer-matching
    bare category id and at least four correct vulnerable labels. Failed
    tasks count as incorrect on both fields.
    """
    if n_tasks != N_TASKS:
        raise ValueError(f"this floor rule is frozen only for n_tasks={N_TASKS}")
    if category_correct < 0 or vulnerable_correct < 0:
        raise ValueError("counts must be >= 0")
    if category_correct > n_tasks or vulnerable_correct > n_tasks:
        raise ValueError("counts must be <= n_tasks")
    return category_correct < CATEGORY_CORRECT_MIN or vulnerable_correct < VULNERABLE_CORRECT_MIN


def batch_on_floor(arms: dict[str, dict]) -> bool:
    """The batch remains on the floor iff every arm is on the floor."""
    if not arms:
        raise ValueError("arms must not be empty")
    return all(
        arm_on_floor(
            category_correct=int(row["category_correct"]),
            vulnerable_correct=int(row["vulnerable_correct"]),
        )
        for row in arms.values()
    )


def batch_left_the_floor(arms: dict[str, dict]) -> bool:
    """Confirmation leaves the floor iff at least one arm is off the floor."""
    return not batch_on_floor(arms)
