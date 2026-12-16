# For coding agents

Read [README.md](README.md) for what exists and [docs/plan.md](docs/plan.md) for what is decided and what is not.

## Commands

- Tests: `.venv/bin/pytest` (about a minute; needs `npm ci --ignore-scripts` first). Lint: `.venv/bin/ruff check .`
- Data: `.venv/bin/python -m plandl_model.dataset --help`. Scores: `.venv/bin/python -m plandl_model.evaluate --help`

## Layout

- `judge/judge.mjs`: a long-running Node process around the published PlanDL packages. All judgements of a plan come from
  it, through `src/plandl_model/judge.py`. Never reimplement a PlanDL rule in Python.
- `src/plandl_model/`: `generate.py` makes plans, `targets.py` says which commands belong to the main part of the spec,
  `briefs.py` writes descriptions, `pictures.py` draws, `dataset.py` writes the splits, `score.py` and `evaluate.py` score.
- `configs/reward.py`: a reward for reinforcement learning, not used yet.
- `data/`, `runs/`, `.hf/`: generated or downloaded, never committed.

## Rules

- Ask a person before: spending money, creating an account or key, accepting the terms of a model or dataset, and
  publishing a model or data.
- Training data: only what the code here makes, or sources that docs/plan.md lists as usable. Never plans or pictures of
  plandl.com users. Never text written by Claude, GPT or Gemini, until the question in the plan is settled.
- The test split is never trained on. Splits share no layout; keep it so.
- The versions of the `plandl` packages are pinned exactly, because `judge.mjs` uses an internal entry point. After
  raising them, run the tests and make the data again.
- Say what was measured and what was assumed. Report failed runs.
