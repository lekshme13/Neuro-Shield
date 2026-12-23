# Can two models identify more attack types?

**Research result** — On the February UNSW-NB15 capture, the two-stage candidate got 1,393,942 of 1,452,842 labels right (95.95%). It raised 5,134 false alerts on 1,153,774 normal flows (4.45 per 1,000). It met both numerical goals on this capture. We explored the cutoff after reviewing earlier results, so these numbers need confirmation on new data.

The Android prototype still uses the [nine-input session model](../MODEL_CARD.md). This study uses the [full UNSW-NB15 flow files](ten-class.md#separate-study-on-the-full-flow-files). See the [dataset attribution](unsw-nb15.md#attribution).

## What changed

1. A binary XGBoost detector scores a flow. A score below the cutoff gives a final label of Normal. We round to four decimal places before comparing. Ties at the cutoff count as alerts.
2. A second XGBoost model sees flagged flows and picks one of nine attack types. During training it sees only actual attacks. It cannot recover an attack that the detector marked Normal.

We tested three versions of the second model with the same detector. The plain version uses attacks in the original training sample. The weighted version gives rarer types more influence using the inverse square root of each class count, scaled to average one. The expanded version applies the same weighting to a larger pool capped at 25,000 records per type. The February comparison uses 5,933 January attacks for plain and weighted, and 12,557 for expanded. This changes the amount of training data as well as the model design.

## Results on later traffic

Exact accuracy counts the correct label across all ten classes. Mean attack recall gives each attack type equal weight. Attack macro F1 also counts how often the predicted type was wrong. Both measures include attacks missed at stage one. Normal traffic alone accounts for 79.41% of the February test.

| Method | Exact accuracy | Mean attack recall | Attack macro F1 | False alerts per 1,000 normal |
| --- | ---: | ---: | ---: | ---: |
| [One stage with port groups](ten-class.md) | 96.41% | 46.19% | 0.457 | 12.75 |
| Two stages, plain, 0.90 | 96.44% | 40.86% | 0.427 | 4.45 |
| Two stages, weighted, 0.90 | 95.98% | 48.60% | 0.476 | 4.45 |
| Two stages, expanded, 0.90 | 95.95% | 54.56% | 0.511 | 4.45 |

We selected the expanded version at 0.90 for further research because it had the strongest February attack macro F1 among the tested two-stage settings meeting both goals. It made 9,571 fewer false alerts than the one-stage baseline but missed 9,604 more attacks. The share of all actual attacks correctly named fell from 87.49% to 82.02%. The gain in average recall reflects improvements across several rare types.

![Per-attack recall on February traffic](two-stage.svg)

| True type | Examples | One stage correct | Two stages correct | Marked normal by stage one |
| --- | ---: | ---: | ---: | ---: |
| Analysis | 2,151 | 16 | 411 | 156 |
| Backdoor | 1,795 | 62 | 929 | 115 |
| DoS | 15,186 | 1,092 | 3,279 | 630 |
| Exploits | 39,116 | 32,435 | 20,730 | 1,534 |
| Fuzzers | 19,195 | 13,236 | 4,356 | 12,851 |
| Generic | 207,959 | 204,681 | 204,711 | 247 |
| Reconnaissance | 12,228 | 9,253 | 9,691 | 109 |
| Shellcode | 1,288 | 846 | 1,106 | 88 |
| Worms | 150 | 19 | 89 | 2 |

**Two different problems need attention.** First, the detector marked 12,851 Fuzzers flows as normal. Second, the type classifier called 7,809 Exploits flows Backdoor. Only 929 of 19,278 Backdoor predictions were correct (4.82% precision), even as Backdoor recall rose to 51.75%. A reviewer should treat these names as research predictions. The next experiment should measure Fuzzers misses at stage one and Backdoor precision at stage two separately.

## Why the cutoff matters

The detector score is a model output. A score of 0.90 does not establish a 90% chance of an attack. The first three cutoffs targeted 1, 3 and 5 false alerts per 1,000 normal calibration records. The strictest of these gave 0.99 per 1,000 in January and 12.23 in February. We then explored three stricter fixed cutoffs. This second comparison reuses the test capture.

| Expanded model, February | Cutoff | Exact accuracy | Attacks flagged | Missed attacks | False alerts per 1,000 normal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default | 0.5000 | 95.90% | 98.14% | 5,552 | 13.25 |
| Calibration target 1 | 0.5398 | 95.94% | 97.95% | 6,120 | 12.23 |
| Strict 90 | 0.9000 | 95.95% | 94.74% | 15,732 | 4.45 |
| Strict 95 | 0.9500 | 95.91% | 93.66% | 18,974 | 2.69 |
| Strict 99 | 0.9900 | 95.34% | 88.10% | 35,582 | 0.71 |

On the separate **grouped test** of 503,839 flows, the expanded model at 0.90 reached 97.81% accuracy and 0.17 false alerts per 1,000 normal flows. Mean attack recall rose from 51.47% to 55.40%, while attack macro F1 fell from 0.543 to 0.532. These tests can share rows. Never pool their results.

## How we checked the comparison

- We retained the [previous baseline](../full-results.json), the four input hashes, all ten labels, the same 300,000 detector training rows per split and the same test rows. We used the same 41 inputs and training vocabulary. Both models use 100 trees per boosting class, depth 6, learning rate 0.1 and seed 42.
- We kept related rows together by hashing 39 common fields before adding port groups. The later test trains on January and excludes patterns present in February. The grouped split holds out about one fifth of patterns across captures.
- Of the remaining unused groups, one quarter supplied calibration rows (186,305 chronological and 354,651 grouped). Only the rest could supply extra training attacks. Calibration contained just one January Worms example. A second independent capture is needed before drawing conclusions about rare types.
- We reloaded the saved models and verified that all original calibration and test confusion matrices matched. The [report](../two-stage-results.json) gives every combination, training counts and software versions. Rows are true labels and columns are predictions in the listed label order.

## Reproduce the study

Use Python 3.12 from the project folder. Place the [Kaggle archive](https://www.kaggle.com/datasets/mrwellsdavid/unsw-nb15) containing `UNSW-NB15_1.csv` through `UNSW-NB15_4.csv` at `data/unsw-nb15/flows.zip`. The training command requires a new output folder. Skip training if you already extracted the trusted local model package into the project folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-research.txt
.\.venv\Scripts\python.exe two_stage.py data/unsw-nb15/flows.zip --output two-stage-models
.\.venv\Scripts\python.exe plot_two_stage.py two-stage-models/two-stage-results.json my-chart.svg
```

## Score a sample

Use a headerless sample in original UNSW-NB15 order, with either 47 fields or all 49 fields. The scorer ignores the two trailing labels. Keep the sample under 2 MiB and at most 5,000 rows. After extracting the third flow CSV into `data/unsw-nb15/`, run the following commands in PowerShell.

```powershell
Get-Content data/unsw-nb15/UNSW-NB15_3.csv -TotalCount 500 | Set-Content -Encoding utf8 data/unsw-nb15/sample.csv
.\.venv\Scripts\python.exe score_flows.py two-stage-models/chronological data/unsw-nb15/sample.csv --method expanded --rule strict_90 --output predictions.csv
```

The [scorer](../score_flows.py) writes only record number, detector score, cutoff and prediction, in input order. Use a new output name for each run. Treat samples and predictions as private. The source archive excludes the raw flows and fitted XGBoost files. [Training code](../two_stage.py) · [Tests](../tests/test_two_stage.py)
