"""Scores a file of answers against a test split, with the published PlanDL checker.

    python -m plandl_model.evaluate --truth data/trial/test.truth.jsonl --answers runs/trial/answers.jsonl

An answers file has one row per test row, in the same order, with the model's text under "response", "output" or "text".
Test rows may also be briefs with no plan, as in eval/briefs.jsonl. `--task text` (the default) scores answers against
their briefs; `--task picture` against the true plans.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .judge import Judge
from .score import brief_score, judge_answer, match
from .targets import outside_main


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def answer_text(row: dict) -> str:
    for key in ("response", "output", "text"):
        if isinstance(row.get(key), str):
            return row[key]
    raise ValueError(f"No answer text in a row with the keys {sorted(row)}")


def score_one(judge: Judge, truth: dict, answer: str, task: str) -> dict:
    result = judge_answer(judge, answer)
    furnished = truth["brief"]["furnished"]
    warnings = [w for w in result["warnings"] if furnished or w["code"] != "MISSING_FIXTURE"]
    row = {
        "id": truth["id"], "valid": result["valid"], "clean": result["valid"] and not warnings,
        "errors": [e["code"] for e in result["errors"]], "warnings": [w["code"] for w in warnings],
        "outside_main": outside_main(result["source"]) if result["valid"] else [],
        "copied": result["source"].strip() == truth.get("plan", "").strip(), "plan": result["source"],
    }
    if task == "picture":
        if result["valid"]:
            row["match"] = match(result["model"], judge.model(truth["plan"])["model"], warnings)
        else:
            row["match"] = {"score": 0.0, "uncapped": 0.0, "misplaced": False, "parts": {}, "rooms_found": 0.0}
    else:
        # An answer that is no plan does nothing the brief asked for.
        asked = {"rooms": True, "areas": truth["brief"]["areas"], "total": truth["brief"]["total"],
                 "entrance": truth["brief"]["entrance"], "open_kitchen": truth["brief"]["open_kitchen"],
                 "terrace": truth["brief"]["terrace"], "furnished": True}
        row["brief"] = (brief_score(result["model"], truth["brief"]) if result["valid"]
                        else {part: 0.0 if wanted else None for part, wanted in asked.items()})
    return row


def _mean(values: list[float | None]) -> float | None:
    values = [float(value) for value in values if value is not None]
    return round(sum(values) / len(values), 3) if values else None


def summarize(rows: list[dict], task: str) -> dict:
    summary = {
        "plans": len(rows), "valid": _mean([row["valid"] for row in rows]), "clean": _mean([row["clean"] for row in rows]),
        "warnings_per_valid_plan": _mean([len(row["warnings"]) for row in rows if row["valid"]]),
        "copied": sum(row["copied"] for row in rows),
        "error_codes": dict(Counter(code for row in rows for code in set(row["errors"])).most_common(8)),
        "warning_codes": dict(Counter(code for row in rows for code in set(row["warnings"])).most_common(8)),
    }
    if task == "picture":
        summary["match"] = _mean([row["match"]["score"] for row in rows])
        summary["match_uncapped"] = _mean([row["match"]["uncapped"] for row in rows])
        summary["rooms_found"] = _mean([row["match"]["rooms_found"] for row in rows])
    else:
        summary["brief"] = {part: _mean([row["brief"][part] for row in rows]) for part in rows[0]["brief"]}
    return summary


def evaluate(truth: list[dict], answers: list[str], task: str) -> tuple[dict, list[dict]]:
    if len(truth) != len(answers):
        raise ValueError(f"{len(answers)} answers for {len(truth)} test rows")
    with Judge() as judge:
        rows = [score_one(judge, *pair, task) for pair in zip(truth, answers)]
    return summarize(rows, task), rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--task", choices=("text", "picture"), default="text")
    parser.add_argument("--rows", type=Path, help="also write each answer's own result here, as JSONL")
    args = parser.parse_args()
    summary, rows = evaluate(read_rows(args.truth), [answer_text(row) for row in read_rows(args.answers)], args.task)
    if args.rows:
        args.rows.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
