"""A reward for Soup's GRPO (`training.reward_fn: ./configs/reward.py`): what `plandl check` says of a plan.

Not used by the trial. The checker alone can be pleased by a plan that does nothing it was asked: an empty room has no
warnings. So a data row must carry its `brief`, and most of the reward is for doing what the brief says.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from plandl_model.judge import Judge  # noqa: E402
from plandl_model.score import brief_score, judge_answer  # noqa: E402

_judge: Judge | None = None


def reward(judge: Judge, answer: str, brief: dict) -> float:
    """0 for no plan; up to 0.2 for a valid one, 0.3 for few warnings and 0.5 for doing what the brief asks."""
    result = judge_answer(judge, answer)
    if not result["valid"]:
        return 0.0
    parts = [value for value in brief_score(result["model"], brief).values() if value is not None]
    done = sum(parts) / len(parts)
    # Warnings count only as far as the brief is met, so leaving things out does not pay.
    return 0.2 + done * (0.5 + 0.3 / (1 + len(result["warnings"])))


def reward_fn(completions: list, brief: list[dict] | None = None, **_: object) -> list[float]:
    global _judge
    if brief is None:
        raise ValueError("Every GRPO row needs a `brief` (see plandl_model.briefs)")
    _judge = _judge or Judge()
    texts = [c if isinstance(c, str) else c[-1]["content"] for c in completions]
    return [reward(_judge, text, record) for text, record in zip(texts, brief)]
