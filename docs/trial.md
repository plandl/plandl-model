# The trial: a 0.6B text model, trained on a Mac

16 December 2026. The question was whether the whole chain works: make data, train through Soup's MLX backend, sample,
score. It does. **The model is not usable: none of its plans is valid.**

## Results

One answer per brief, always the likeliest next word (temperature 0).

| | 60 generated test briefs | 12 briefs worded differently |
| --- | --- | --- |
| Untrained Qwen3-0.6B, valid plans | 0 | 0 |
| Trained, valid plans | **0** | **0** |
| The true plans, scored as if they were answers | 60 | |

The untrained model has never seen PlanDL: no answer even starts a plan, and 18 of 60 were still thinking at the limit of
2,000 tokens. The trained one writes PlanDL from the first line to the last. What it gets wrong is numbers:

- Its grammar is almost perfect: one wrong parameter in 60 plans. A few name a room twice or one that does not exist.
- A typical answer has 41 lines and 9 errors; the best have 2. Most say that furniture, a window or a door does not fit
  on its wall at the place given.
- 58% of its offsets are exactly 1000 mm. In the true plans the commonest offset, 0, makes up 11%. It writes the
  likeliest number and does not work out the right one.
- With only the rooms kept, 21 of 60 answers are valid. In those 21 the right rooms are there (97%), but the total area is
  within 10% of the brief in 19%, and single areas in 18%.

![The model's answers with the refused lines taken out, beside the true plans](trial-examples.png)

These are the first three of the 21 whose rooms are valid, so they flatter the model. The lines the checker refuses
were taken out before drawing.

## What it was

- Base: [mlx-community/Qwen3-0.6B-bf16](https://huggingface.co/mlx-community/Qwen3-0.6B-bf16), Apache-2.0, revision
  `42096995f6402fde107068cf530136fe64b604f8`, a download of 1.2 GB.
- Data: 1,600 generated plans with one brief each, 1.5 million tokens, seen once. Settings in [soup.yaml](../soup.yaml).
- Soup 0.78.1 on an M1 Pro with 16 GB: 47 minutes, about 500 tokens a second. Loss fell from 1.16 to 0.21, and was the
  same on the validation rows (0.21), so it had not begun to memorise.

A low loss says little here: most of a plan is fixed words, and the few numbers decide whether it is valid.

## What it suggests

Untested guesses, for the pilot:

- The language itself is cheap to learn. Geometry is the hard part, and needs a larger model and many more plans.
- Offsets could be easier to learn if plans were written with fewer of them, for example `AT=CENTER` where that is true.
- Sampling several answers and keeping the one the checker likes best should help most once some answers are valid.

## Pictures

No model was trained to read pictures. Soup's path for it was tried on this Mac with a tiny Qwen3.5 model with random
weights and six rows: it accepts [the draft settings](../configs/pictures-gpu.yaml), takes rows with pictures and text rows
with a blank picture in one run, and saves an adapter. That shows the code runs, and nothing about quality, speed or
memory.
