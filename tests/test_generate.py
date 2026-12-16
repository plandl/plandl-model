import subprocess

from plandl_model.dataset import build, shape
from plandl_model.evaluate import read_rows
from plandl_model.generate import make_plan
from plandl_model.judge import ROOT
from plandl_model.targets import outside_main


def test_most_seeds_give_a_plan(plans):
    assert len(plans) >= 20


def test_every_plan_is_clean_and_on_target(judge, plans):
    for plan in plans:
        assert judge.check(plan.source) == {"errors": [], "warnings": []}
        assert outside_main(plan.source) == []


def test_the_published_cli_agrees_with_the_judge(plans, tmp_path):
    for number, plan in enumerate(plans[:3]):
        file = tmp_path / f"{number}.plandl"
        file.write_text(plan.source)
        run = subprocess.run(["npx", "--no-install", "plandl", "check", str(file), "--strict"], cwd=ROOT, capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr


def test_a_seed_always_gives_the_same_plan(judge):
    seed = next(s for s in range(50) if make_plan(s, judge))
    assert make_plan(seed, judge) == make_plan(seed, judge)


def test_unfurnished_and_full_targets(judge):
    bare = [p for p in (make_plan(s, judge, furnished=False) for s in range(12)) if p]
    assert bare and all(" DEPTH=" not in p.source and "\nBED " not in p.source for p in bare)
    full = [p for p in (make_plan(s, judge, target="full") for s in range(40)) if p]
    assert any(outside_main(p.source) for p in full)


def test_outside_main_finds_commands_and_keys_but_not_label_text():
    plan = 'VERSION 1.0\n# ROOF TYPE=HIP\nROOM NAME=A LABEL="HALF=TOP" X=[0,1] Y=[0,1]\nWINDOW WALL=A_TOP OFFSET=0 WIDTH=1m CURTAINS=TRUE\nPOOL WALL=A_TOP'
    assert outside_main(plan) == ["POOL", "WINDOW.CURTAINS"]


def test_build_writes_splits_that_share_no_layout(tmp_path):
    report = build(tmp_path, {"train": 12, "val": 3, "test": 3}, pictures=True, furnish="mixed", workers=2)
    rows = {split: read_rows(tmp_path / f"{split}.truth.jsonl") for split in ("train", "val", "test")}
    assert [len(r) for r in rows.values()] == [12, 3, 3] == [s["plans"] for s in report["splits"].values()]
    shapes = [shape(row["plan"]) for split in rows.values() for row in split]
    assert len(shapes) == len(set(shapes))
    chat = read_rows(tmp_path / "train.jsonl")[0]["messages"]
    assert [m["role"] for m in chat] == ["user", "assistant"] and chat[1]["content"].startswith("VERSION 1.0\nGRID ")
    for row in read_rows(tmp_path / "train.pictures.jsonl"):
        assert (tmp_path / "pictures" / row["image"]).stat().st_size > 5000
    assert len(list((tmp_path / "pictures").iterdir())) == 18
