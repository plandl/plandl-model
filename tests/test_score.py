import importlib.util
import re
from math import dist

import pytest

from plandl_model import briefs
from plandl_model.evaluate import evaluate
from plandl_model.judge import ROOT
from plandl_model.pictures import WORDS, draw, font_for
from plandl_model.score import brief_score, extract, judge_answer, match

# The example of PlanDL's own core specification.
EXAMPLE = """VERSION 1.0
GRID LINES_X=[4m,5.4m,7.2m] LINES_Y=[3m,6m]
ROOM NAME=Bedroom TYPE=BEDROOM X=[0,1] Y=[0,1]
ROOM NAME=Hall TYPE=CIRCULATION X=[1,2] Y=[0,1]
ROOM NAME=Bath TYPE=BATHROOM X=[2,3] Y=[0,1]
ROOM NAME=Living TYPE=LIVING X=[0,2] Y=[1,2]
ROOM NAME=Kitchen TYPE=KITCHEN X=[2,3] Y=[1,2]
DOOR BETWEEN=[OUTSIDE,Hall] SIDE=BOTTOM WIDTH=1m AT=CENTER
DOOR BETWEEN=[Hall,Bedroom] WIDTH=800mm AT=END
DOOR BETWEEN=[Hall,Bath] WIDTH=800mm
OPENING BETWEEN=[Hall,Living] WIDTH=1m AT=CENTER
OPENING BETWEEN=[Living,Kitchen] WIDTH=1.2m AT=START
WINDOW WALL=Bedroom_LEFT OFFSET=800mm WIDTH=1.2m
WINDOW WALL=Living_TOP OFFSET=1.5m WIDTH=2m
WINDOW WALL=Kitchen_RIGHT OFFSET=1m WIDTH=1m
BED WALL=Bedroom_LEFT OFFSET=650mm WIDTH=1.6m NIGHTSTANDS=BOTH
WARDROBE WALL=Bedroom_RIGHT OFFSET=0mm WIDTH=1.6m
SOFA WALL=Living_LEFT OFFSET=200mm PADDING=100mm WIDTH=2.2m
TV_STAND WALL=Living_RIGHT OFFSET=1.4m WIDTH=1.4m
SINK WALL=Kitchen_TOP OFFSET=0mm WIDTH=800mm
OVEN WALL=Kitchen_TOP OFFSET=800mm WIDTH=600mm
FRIDGE WALL=Kitchen_RIGHT OFFSET=0mm WIDTH=600mm
SHOWER WALL=Bath_TOP OFFSET=0mm WIDTH=900mm
SINK WALL=Bath_RIGHT OFFSET=1.2m WIDTH=600mm
TOILET WALL=Bath_RIGHT OFFSET=300mm WIDTH=500mm
"""


@pytest.fixture(scope="module")
def example(judge):
    return judge.model(EXAMPLE)["model"]


def without(*starts: str) -> str:
    return "\n".join(line for line in EXAMPLE.splitlines() if not line.startswith(starts)) + "\n"


def test_a_plan_matches_itself(example):
    result = match(example, example, [])
    assert result["score"] == pytest.approx(100) and all(v == pytest.approx(1) for v in result["parts"].values())


def test_names_and_writing_do_not_matter_but_places_do(judge, example):
    renamed = EXAMPLE.replace("Living", "Salon").replace("4m,5.4m,7.2m", "+4000mm,+1400mm,+1800mm")
    assert match(judge.model(renamed)["model"], example, [])["score"] == pytest.approx(100)
    upside_down = judge.model(re.sub(r"_(TOP|BOTTOM)", lambda m: "_" + {"TOP": "BOTTOM", "BOTTOM": "TOP"}[m[1]],
                                     EXAMPLE.replace("Y=[0,1]", "Y=[a]").replace("Y=[1,2]", "Y=[0,1]").replace("Y=[a]", "Y=[1,2]")
                                     .replace("SIDE=BOTTOM", "SIDE=TOP")))
    assert upside_down["errors"] == []
    assert match(upside_down["model"], example, [])["score"] < 60


def test_leaving_things_out_costs_points_and_a_misplaced_piece_caps_the_score(judge, example):
    bare = match(judge.model(without("SOFA", "BED", "TV_STAND", "WARDROBE"))["model"], example, [])
    assert 80 < bare["score"] < 95 and bare["parts"]["overlap"] == 1
    clash = judge.model(EXAMPLE.replace("TOILET WALL=Bath_RIGHT OFFSET=300mm", "TOILET WALL=Bath_RIGHT OFFSET=1100mm"))
    assert match(clash["model"], example, clash["warnings"])["score"] == 80


def test_extract_takes_the_plan_out_of_what_surrounds_it():
    wrapped = f"<think>A hall first.</think>Here it is:\n```plandl\n{EXAMPLE}```\nEnjoy!"
    assert extract(wrapped) == EXAMPLE
    assert extract("\n\n" + EXAMPLE) == EXAMPLE


def test_nonsense_is_invalid_and_never_stops_the_judge(judge):
    for answer in ("", "I cannot do that.", "VERSION 1.0", "VERSION 1.0\nGRID LINES_X=[1e999] LINES_Y=[-1m]", "ROOM " * 4000):
        assert judge_answer(judge, answer)["valid"] is False
    assert judge_answer(judge, EXAMPLE)["valid"] is True


def test_a_plan_meets_its_own_brief_and_its_text_agrees(judge, plans):
    for number, plan in enumerate(plans):
        model = judge.model(plan.source)["model"]
        facts = briefs.facts(model, True)
        text = briefs.write(facts, number)
        said = briefs.stated(facts, text)
        assert all(value in (None, 1.0) for value in brief_score(model, said).values()), (text, brief_score(model, said))
        assert (said["entrance"] is None) == ("entrance is" not in text)


def test_a_brief_marks_wrong_rooms_and_sizes(judge, example):
    facts = briefs.facts(example, True)
    assert facts["entrance"] == "BOTTOM" and facts["open_kitchen"] and facts["rooms"]["BEDROOM"] == 1
    wrong = brief_score(example, {**facts, "rooms": {**facts["rooms"], "BEDROOM": 3}, "total": 90, "entrance": "LEFT"})
    assert wrong["rooms"] < 1 and wrong["total"] == 0 and wrong["entrance"] == 0


def test_evaluate_counts_valid_clean_and_empty_answers(example):
    facts = briefs.facts(example, True)
    truth = [{"id": str(i), "plan": EXAMPLE, "brief": facts} for i in range(3)]
    summary, rows = evaluate(truth, [EXAMPLE, without("SINK"), "sorry"], "text")
    assert (summary["valid"], summary["clean"]) == (0.667, 0.333)
    assert rows[2]["brief"]["rooms"] == 0 and "MISSING_FIXTURE" in summary["warning_codes"]
    summary, _ = evaluate(truth, [EXAMPLE, without("SINK"), "sorry"], "picture")
    assert 60 < summary["match"] < 67


def test_the_reward_prefers_doing_what_was_asked(judge, example):
    spec = importlib.util.spec_from_file_location("reward", ROOT / "configs" / "reward.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    facts = briefs.facts(example, True)
    empty_room = ("VERSION 1.0\nGRID LINES_X=[4m] LINES_Y=[4m]\nROOM NAME=A X=[0,1] Y=[0,1]\n"
                  "DOOR BETWEEN=[OUTSIDE,A] WIDTH=900mm SIDE=LEFT")
    asked = [EXAMPLE, without("SINK"), empty_room, "no"]
    rewards = module.reward_fn([[{"role": "assistant", "content": text}] for text in asked], brief=[facts] * 4)
    assert rewards == sorted(rewards, reverse=True) and rewards[0] == pytest.approx(1) and rewards[2] < 0.4 and rewards[3] == 0


def test_door_leaves_are_as_long_as_their_doors(example):
    doors = [o for o in example["openings"] if o["type"] == "DOOR"]
    assert len(doors) == 3
    for door in doors:
        for edge in ("closed", "open"):
            assert dist(door["leaf"]["hinge"].values(), door["leaf"][edge].values()) == pytest.approx(door["width"])
        middle = [(door["start"][axis] + door["end"][axis]) / 2 for axis in "xy"]
        assert dist(door["leaf"]["hinge"].values(), middle) < door["width"]


def test_every_label_has_its_letters():
    missing = font_for("\uffff", 40, False).getmask("\uffff")
    for words in [*(word for names in WORDS.values() for word in names.values()), "m²"]:
        for letter in words.replace(" ", ""):
            for plain in (True, False):
                mask = font_for(letter, 40, plain).getmask(letter)
                assert mask.getbbox() and bytes(mask) != bytes(missing), letter


def test_pictures_are_repeatable_and_differ_by_seed(example):
    assert draw(example, 1).tobytes() == draw(example, 1).tobytes()
    assert draw(example, 1).tobytes() != draw(example, 2).tobytes()
    assert all(max(draw(example, seed).size) <= 1280 for seed in range(6))
