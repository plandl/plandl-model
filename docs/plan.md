# Plan: a model that writes PlanDL

December 2026. Prices, licences and terms were read on 16 December 2026. Nothing here has been bought, and no model of
use exists yet. Numbers marked *assumed* are guesses to be replaced by the first paid hour.

## What to decide

1. **Who may write the training text?** The sentence templates and generator code in this repository were written with
   Claude. Anthropic's terms restrict training on Claude's output, and its own pages do not agree on where the line is
   ([section 6](#6-risks-and-open-questions)). Ask Anthropic, or rewrite the templates by hand, before any real run.
2. **Base model**: Qwen3.5-4B for the pilot, then Qwen3.5-9B. Both Apache-2.0.
3. **Data**: code-made plans only at first, or also Swiss Dwellings (real apartments, CC BY 4.0)?
4. **Money**: up to $60 for the pilot. The full run, up to $700, is decided after the pilot's results.
5. **Real plans for the test set**: about 30 that you own or may use. Without them nothing can be said about real pictures.

## 1. Goal

Two tasks, scored apart, always without the spec in the prompt and with one answer per question.

| | Text → PlanDL | Picture → PlanDL |
| --- | --- | --- |
| Valid (`plandl check` finds no error) | 98% | 95% |
| Clean (no warnings either) | 85% | 70% |
| Does what was asked | rooms, total area, entrance, terrace each ≥ 90% right; areas within 10% | match ≥ 90 on generated pictures, ≥ 80 on real ones |
| Test set | 500 generated briefs, and 100 briefs written by people. The 12 in [eval/briefs.jsonl](../eval/briefs.jsonl) are a stopgap that Claude wrote | 500 generated pictures, and about 30 real plans |

"Match" is 0 to 100 against the true plan: furniture 25, room overlap 20, doors 20, sizes 10, windows 10, room types 10,
neighbours 5, and at most 80 if furniture is misplaced. The weights are those of
[the PlanDL vision test](https://plandl.org/blog/vision-models/); the code in this repository is a new implementation.

**To beat**, from that post, for pictures of real houses. These models had the spec in the prompt and several attempts
with the checker's messages:

| Model | Score | Cost per plan |
| --- | --- | --- |
| GPT-6.2 Sol, medium | 82.9 (94.3 uncapped) | $0.127 |
| GPT-6.1 Terra, medium | 80.5 | $0.059 |
| Claude Opus 5.5, medium | 77.4 | $0.267 |
| Claude Sonnet 5.5, medium | 60.2 | |
| Qwen3 VL 235B (pilot test) | 12.6 | |
| Gemma 3 27B, Ministral 3 14B (pilot test) | 0.0 | |

So the bar is high, and open models start near zero. A small model is worth having if it comes close at a fraction of
the cost, runs on one's own machine, or needs no correction loop. There is no published baseline for text. Both the
baselines and our model must be scored again by one scorer before they are compared; that costs API money.

## 2. Base model

| | Size | Licence | Memory to train (LoRA, batch 1, estimated) | Why |
| --- | --- | --- | --- | --- |
| [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) | 4.7B, 9.3 GB | Apache-2.0 | 20–27 GB | **Pilot.** Reads documents nearly as well as the 9B (OmniDocBench 86.2) |
| [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) | 9.7B, 19.3 GB | Apache-2.0 | 30–38 GB | **Full run.** 87.7; fits one 48 GB card |
| [Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) | 27.8B, 55.6 GB | Apache-2.0 | 68–77 GB | Only if the 9B stops improving. 91.1 |

All three are open downloads that take pictures and text, so one model can do both tasks. Fallback from another family:
[Ministral 3 8B](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512-BF16).

**What [Soup](https://trysoup.dev/) can do** (0.78.1, Apache-2.0, labelled alpha by its author):

- On a Mac it trains text models only. That works here, though the 0.6B model it made wrote
  no valid plan in 72: grammar right, numbers wrong. See [the trial](trial.md).
- Pictures use its `transformers` backend, which for a real model means an NVIDIA card. So far only a tiny random
  Qwen3.5 model has been trained that way, on this Mac with six rows: it ran ([draft settings](../configs/pictures-gpu.yaml)).
- It skips rows without a picture, so a run with both tasks needs a blank picture on the text rows. That ran too.
- It also trains on the words of the question, not just the answer. Harmless for the one fixed line
  that goes with a picture; with briefs in the same run, the model also spends effort learning to write briefs.
- Its automatic choice of layers trains only part of Qwen3.5, so the draft settings name them.
- It has no reinforcement learning for pictures.
- Its own `merge`, `serve` and `export` load text models only, so a picture model is merged and served with other tools.

If Soup gets in the way on the GPU, [TRL](https://github.com/huggingface/trl) (which Soup uses underneath) takes the
same data.

## 3. Data

**Made by code.** The generator lays out a house, picks doors, windows and furniture, and keeps only plans in which the
checker finds no error and no warning. It then measures the plan, writes a brief from those facts, and draws the picture
itself in four styles (estate agent, CAD, blueprint, sketch) that are not PlanDL's own, with labels in four languages,
metres or feet, and scanner wear. A plan costs about a quarter of a second, so 100,000 take about seven hours on one
core. The training target is set with `--target main` or `--target full`, to follow the split of the PlanDL spec.

Its limits today: one storey, rectangular rooms in two or three rows, and few house shapes. A model trained on it will
know those houses and little else. Widening the generator matters more than a bigger model.

**Descriptions.** Templates now. For variety, an openly licensed model (Qwen3.8-27B) rewords them, and a rewording is
kept only if every number and room survives. People write the test briefs.

**Public data that a commercial model may use, with credit:**

| Source | Licence | Use |
| --- | --- | --- |
| [Swiss Dwellings v3](https://zenodo.org/records/7788422), 45,176 real apartments as vectors | CC BY 4.0 | Best source of real layouts. Needs a converter to PlanDL |
| [Modified Swiss Dwellings](https://data.4tu.nl/datasets/e1d89cb5-6872-48fc-be63-aadd687ee6f9) | CC BY 4.0 (the Kaggle copy says CC BY-SA) | The same homes, cleaned. Take it from 4TU only |
| [Synthetic floor plans for transcription](https://huggingface.co/datasets/benikm91/synthetic-floorplans-for-transcription) | CC BY 4.0 | More drawing styles |
| ProcTHOR-10K | Apache-2.0 | Furnished synthetic homes |

On hold because its stated licences conflict: [ResPlan](https://github.com/m-agour/ResPlan). Not for training, because they are
non-commercial, closed or unclear: CubiCasa5K, CVC-FP, RPLAN, Tell2Design, LIFULL, R2V, R3D, Structured3D, 3D-FRONT,
ZInD, HouseExpo, FloorPlanCAD, MLStructFP. Plans saved on plandl.com and pictures uploaded there are never used.

**Test set of real plans.** About 30, transcribed and checked by hand, kept out of this repository unless their licence
allows it, and never used in training. Best source: plans you own. The three houses in the blog post are other people's
drawings. The 300 briefs of [HouseBench](https://huggingface.co/datasets/nixuygnay/HouseBench_Taskbooks) (CC BY 4.0) could
test text.

## 4. Method

1. **Supervised fine-tuning** (LoRA) on both tasks. The trial suggests the language comes
   quickly and the geometry does not, so watch valid plans, not the loss.
2. **Measure**, then widen the generator where it fails. Repeat until the generated test stops improving.
3. **Then the checker as teacher.** For pictures: sample eight answers, keep the best by checker and match, train on
   those, repeat. For text, GRPO is also possible in Soup, with [configs/reward.py](../configs/reward.py).
   Worth trying only once most answers are valid: before that, plain examples teach more per dollar. The checker alone is
   a bad reward, since an empty room has no warnings; most of the reward must be for the brief or the match.
4. **At run time**, one retry with the checker's message, reported separately from the single-answer score.

## 5. Cost and time

On-demand prices per hour: [RunPod](https://www.runpod.io/pricing) L40S 48 GB $1.09, A100 80 GB $2.09, H100 80 GB $2.89;
[Lambda](https://lambda.com/pricing) H100 $3.79; [Modal](https://modal.com/pricing) L40S $1.99, H100 $4.29.

| | Work | GPU time | GPU cost | Budget |
| --- | --- | --- | --- | --- |
| **Pilot**, 4B | 20,000 briefs and 20,000 pictures, once: 62M tokens | 6–17 h on an L40S at an *assumed* 1,000–3,000 tokens/s | $6–19 | $60 |
| **Full run**, 9B | 100,000 of each, once: 310M tokens | 29–86 h on an H100, same assumption | $83–249 | |
| One round of step 3 | 160,000 sampled answers, then 40M tokens of training | 9–33 h | $27–96 | |
| **Full, together** | | 38–119 h | $110–345 | $700 |

The speeds are assumed, not measured, and carry most of the uncertainty. The pilot's first hour measures them, and the
estimate is redone before going on. The larger budget leaves room for failed starts and repeats. Making data costs
nothing; rewording 100,000 briefs with an open model adds a few GPU hours. Scoring commercial baselines again is not
included.

## 6. Risks and open questions

**May the data be made with commercial models?** Treat it as no until you decide.

- Anthropic's [Usage Policy](https://www.anthropic.com/legal/aup) forbids using outputs to train an AI model "without
  prior authorization from Anthropic". A [help page](https://support.claude.com/en/articles/12326764-can-i-use-my-outputs-to-train-an-ai-model)
  also says written permission is needed, allows some narrow non-competing tools, and lists outputs used as training
  targets among what is not allowed. PlanDL writing is narrow, but it is also text generation.
- OpenAI's [Services Agreement](https://openai.com/policies/services-agreement/), section 3.3(e), forbids using output to
  develop models that compete with its products, with small exceptions.
- [Gemini API terms](https://aistudio.google.com/docs/terms) forbid competing models too.
- Openly licensed models (Apache-2.0: Qwen, Gemma 4, Mistral Small) have no such clause.

**This already touches the repository.** Claude wrote the generator and the sentence templates. The plans are composed by
that code at random and filtered by the checker, but the briefs contain Claude's sentences almost word for word. The
cautious course is to ask Anthropic in writing, or to write the templates by hand (about 60 phrases in
[briefs.py](../src/plandl_model/briefs.py)) and treat the code question separately. The PlanDL examples and spec, partly
written with Claude, are not training data. This is a reading of public pages, not legal advice.

Other risks:

- **Generated pictures are not real ones.** The likeliest failure: 95 on our pictures, 30 on a real brochure. Only the
  real test set shows it.
- **The language moves.** Published PlanDL is 0.9.0 and the spec is being split. Data is regenerated per version; the
  model must be retrained for new commands.
- **Soup is young** and mostly one person's work. The data format is common, so leaving it costs little.
- **Not settled by anyone:** whether trained weights count as adapted material under CC BY-SA, and whether the publishers
  of Swiss Dwellings cleared every plan's rights.
- **Not checked yet:** memory and speed on a real GPU, and training any of the three models above for real.
