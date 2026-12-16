# plandl-model

Data, training and evaluation for a model that writes [PlanDL](https://plandl.org) floor plans from a description or a
picture.

**There is no useful model here yet.** What exists, and what does not:

| | |
| --- | --- |
| Generator of plans, briefs and pictures, filtered by the PlanDL checker | works |
| Evaluation against briefs and true plans | works |
| Trial: a 0.6B text model trained on a Mac with [Soup](https://trysoup.dev/) | done; it writes the language but [no valid plan](docs/trial.md) |
| Reading pictures | pictures and scoring exist; no model has been trained |
| Training on a GPU | planned, with costs, in [docs/plan.md](docs/plan.md); [draft settings](configs/pictures-gpu.yaml), not run |
| Test set of real plans | does not exist |
| Published weights or data | none |

## Set up

Python 3.11 to 3.13 and Node 20 or later. The checker is the published `plandl` npm package, version 0.9.0.

```bash
npm ci --ignore-scripts
```

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/pytest
```

To train on a Mac with Apple silicon, add Soup's MLX backend with the versions the trial used:

```bash
.venv/bin/pip install -r requirements-mac.txt
```

## Make data

```bash
.venv/bin/python -m plandl_model.dataset --out data/trial
```

Every plan is drawn up by code and kept only if the checker has no error and no warning. The splits share no layout.
Options: `--target main` keeps to the main part of the PlanDL spec and `--target full` uses all the generator knows;
`--pictures` also draws each plan as a picture; `--furnish yes|no|mixed`; `--train`, `--val` and `--test` set the sizes.

## Train and score the trial

The base model is a download of 1.2 GB. Training took 47 minutes on an M1 Pro with 16 GB of memory.

```bash
.venv/bin/soup train --config soup.yaml
```

```bash
.venv/bin/soup infer --backend mlx --model runs/trial --input data/trial/test.truth.jsonl --output runs/trial/answers.jsonl --max-tokens 2000 --temperature 0
```

```bash
.venv/bin/python -m plandl_model.evaluate --truth data/trial/test.truth.jsonl --answers runs/trial/answers.jsonl
```

## Where the data comes from

All training data so far is made by the code here. No plans or pictures of PlanDL users are used, and no third-party
floor plans. The code, the sentence templates of the briefs and the 12 test briefs in `eval/` were
written with Claude; what that means for training is
an open question in [the plan](docs/plan.md#6-risks-and-open-questions).

## Licence

[MIT](LICENSE) for the code. A trained model would also carry the licence of its base model.
