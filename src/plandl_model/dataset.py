"""Builds a data set: plans made by code, their briefs, and optionally their pictures.

    python -m plandl_model.dataset --out data/trial --train 1500 --val 60 --test 60

Writes, for each split:
  <split>.jsonl          chat rows {"messages": [...]} for Soup (text to PlanDL)
  <split>.pictures.jsonl LLaVA rows for Soup's vision training, with --pictures (picture to PlanDL)
  <split>.truth.jsonl    what the evaluation needs: the prompt, the brief's facts and the plan
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import briefs
from .generate import make_plan
from .judge import Judge
from .targets import TARGETS, outside_main

TEXT_TASK = "Write a PlanDL floor plan for this brief.\n\n"
PICTURE_TASK = "Write this floor plan in PlanDL."

_judge: Judge | None = None


def _start() -> None:
    global _judge
    _judge = Judge()


def _one(job: tuple[str, str, str, str | None, int]) -> dict | None:
    """One finished example, or None when the seed gives no clean plan. Runs in a worker process."""
    seed, target, furnish, folder, index = job
    furnished = furnish == "yes" or (furnish == "mixed" and index % 4 != 0)
    plan = make_plan(seed, _judge, target, furnished)
    if plan is None:
        return None
    model = _judge.model(plan.source)["model"]
    facts = briefs.facts(model, furnished)
    text = briefs.write(facts, seed)
    row = {"id": seed, "family": plan.family, "prompt": TEXT_TASK + text, "brief": briefs.stated(facts, text), "plan": plan.source}
    if folder:
        from . import pictures

        row["picture"] = f"{seed}.png"
        pictures.draw(model, seed).save(Path(folder) / row["picture"])
    return row


def shape(source: str) -> str:
    """A plan's fingerprint without its furniture: two plans of one shape may not be in different splits."""
    kept = [line for line in source.splitlines() if line.split(" ", 1)[0] in ("GRID", "ROOM", "TERRACE")]
    return hashlib.sha256("\n".join(kept).encode()).hexdigest()[:16]


def build(out: Path, sizes: dict[str, int], target: str = "main", furnish: str = "yes", pictures: bool = False,
          seed: str = "1", workers: int | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    folder = out / "pictures"
    if pictures:
        folder.mkdir(exist_ok=True)
    seen: set[str] = set()
    report: dict = {"target": target, "furnish": furnish, "seed": seed, "splits": {}}
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 2), initializer=_start) as pool:
        for split, size in sizes.items():
            rows: list[dict] = []
            tried = 0
            while len(rows) < size:
                batch = max(32, int((size - len(rows)) * 1.6))
                jobs = [(f"{seed}-{split}-{tried + i}", target, furnish, str(folder) if pictures else None, tried + i)
                        for i in range(batch)]
                tried += batch
                for row in pool.map(_one, jobs, chunksize=8):
                    if row is None or len(rows) >= size or shape(row["plan"]) in seen:
                        continue
                    if target == "main" and outside_main(row["plan"]):
                        raise AssertionError(f"{row['id']} uses {outside_main(row['plan'])}, which the main target lacks")
                    seen.add(shape(row["plan"]))
                    rows.append(row)
            _write(out, split, rows, pictures)
            report["splits"][split] = {
                "plans": len(rows), "seeds_tried": tried, "families": dict(Counter(row["family"] for row in rows)),
                "mean_characters": round(sum(len(row["plan"]) for row in rows) / len(rows)),
                "longest_characters": max(len(row["plan"]) for row in rows),
            }
    if pictures:
        kept = {row["picture"] for split in sizes for row in _read(out / f"{split}.truth.jsonl")}
        for path in folder.iterdir():
            if path.name not in kept:
                path.unlink()
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _write(out: Path, split: str, rows: list[dict], pictures: bool) -> None:
    def save(name: str, items: list[dict]) -> None:
        (out / name).write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    save(f"{split}.jsonl", [{"messages": [{"role": "user", "content": row["prompt"]},
                                          {"role": "assistant", "content": row["plan"].strip()}]} for row in rows])
    save(f"{split}.truth.jsonl", rows)
    if pictures:
        save(f"{split}.pictures.jsonl", [{"image": row["picture"], "conversations": [
            {"from": "human", "value": f"<image>\n{PICTURE_TASK}"}, {"from": "gpt", "value": row["plan"].strip()}]} for row in rows])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--train", type=int, default=1500)
    parser.add_argument("--val", type=int, default=60)
    parser.add_argument("--test", type=int, default=60)
    parser.add_argument("--target", choices=TARGETS, default="main", help="which part of PlanDL the plans may use")
    parser.add_argument("--furnish", choices=("yes", "no", "mixed"), default="yes", help="mixed leaves every fourth plan empty")
    parser.add_argument("--pictures", action="store_true", help="also draw every plan")
    parser.add_argument("--seed", default="1")
    args = parser.parse_args()
    sizes = {"train": args.train, "val": args.val, "test": args.test}
    print(json.dumps(build(args.out, sizes, args.target, args.furnish, args.pictures, args.seed), indent=2))


if __name__ == "__main__":
    main()
