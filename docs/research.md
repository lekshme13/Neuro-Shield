# Comparing detection and attack classification

Neuro Shield asks two questions about each flow. Should someone review it? If so, which type of attack does it resemble? The first question drives alerts. The second tests whether an analyst can rely on a suggested label.

For accuracy across normal traffic and all nine attack types, see the [ten-class follow-up](ten-class.md). It includes grouped validation on the earlier files and a separate test on a later capture.

## Test results

![Detection and classification on 51,758 test flows](unsw-comparison.svg)

Both percentages below use all 33,095 test attacks as their denominator. The last column gives each attack category equal weight. The target was at most five false alerts per 1,000 normal flows on validation. That rate corresponds to at most 93 false alerts among the 18,663 normal test flows.

| Model | Cutoff | False alerts | Flagged | Right type | Attack macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Random Forest, binary | 0.8302 | 91 | 85.21% | — | — |
| Random Forest, ten classes | 0.8288 | 98 | 85.93% | 68.88% | 0.401 |
| XGBoost, binary | 0.8953 | 71 | 85.00% | — | — |
| XGBoost, ten classes | 0.8784 | 77 | 85.55% | 68.98% | 0.483 |
| LightGBM, binary | 0.8896 | 85 | 85.57% | — | — |
| LightGBM, ten classes | Disabled | 0 | 0.00% | 0.00% | 0.000 |
| CatBoost, binary | 0.8944 | 87 | 84.15% | — | — |
| CatBoost, ten classes | 0.8414 | 129 | 84.67% | 67.34% | 0.370 |
| Weighted LightGBM, ten classes | 0.9385 | 75 | 86.11% | 67.66% | 0.539 |
| Neural network, ten classes | 0.9226 | 78 | 84.65% | 67.74% | 0.392 |
| Soft vote, ten classes | 0.8445 | 97 | 85.48% | 68.84% | 0.420 |

### What changed?

- **False alerts.** Binary XGBoost produced the fewest among models that issued alerts. It flagged 28,132 attacks and 71 normal flows. Weighted LightGBM flagged 366 more attacks and four more normal flows.
- **Attack names.** Ten-class XGBoost correctly flagged and named 22,828 attacks. Weighted LightGBM did so for 22,391. Weighting recovered a usable cutoff for LightGBM and gave the strongest average F1 across the nine attack types. Its overall naming rate was lower than XGBoost's because the mix of attack types matters.
- **Rare attacks.** Weighted LightGBM correctly flagged and named 32 of 39 Worms examples, compared with 21 for ten-class XGBoost. On the much larger Exploits category the figures were 4,848 and 7,818 out of 8,843. Neither model named even 4% of Analysis examples correctly. The small Worms count makes that estimate especially uncertain.
- **Neural network and ensemble.** The network reached the 25-epoch limit before converging. Treat this as an initial result. The equal-weight ensemble exceeded the test false-alert target and did not improve overall detection over weighted LightGBM. It includes the unweighted LightGBM probabilities, even though that model alone had no usable cutoff.

No configuration is selected for the app. The next check is to compare stability on multiple grouped development splits and test on independent flows. The current results come from a single lab dataset, and the gap of four false alerts could change on another sample.

## Method

We reused the [UNSW-NB15 dataset audit, references and grouped split](unsw-nb15.md). This is an offline Python experiment. The Android application continues to use the original nine-field session model.

- There are 154,369 training rows, 51,546 validation rows and 51,758 test rows. Identical groups of the 42 inputs stay together. The ID and both target columns are excluded from the inputs.
- All models use the same training-only one-hot encoding for protocol, service and state. An unseen value has all zeros in its category block.
- Binary models score the attack class. Ten-class models add the scores for nine attack types. If that total reaches the cutoff, the most likely attack type becomes the suggested label.
- Each model gets the lowest four-decimal cutoff that keeps false alerts at or below 5 per 1,000 normal validation flows. Tied scores stay together. This permits at most 92 false alerts on 18,421 normal validation flows. No test labels enter training or cutoff choice.
- The test partition has 18,663 normal flows and 33,095 attacks. We fixed the candidates and their decision rules before computing test metrics. We report every candidate. The Random Forest study had already used this test partition, so future deployment claims need a fresh evaluation.

## Four experiments

1. **Compare tree models.** Fit a binary and a ten-class version of Random Forest, XGBoost, LightGBM and CatBoost. The forest uses 64 trees with a maximum depth of 18 and at least two samples per leaf. The boosting models use 100 rounds, a depth limit of 6 and a learning rate of 0.1. These are starting settings for a comparison, without a search for the best parameters.
2. **Give rare types more weight.** Repeat ten-class LightGBM, changing only the training weights. Each row gets a weight proportional to the inverse square root of the count of its class in training. Normalize to a mean weight of one. Compare results with unweighted LightGBM.
3. **Train a neural network.** For the 39 numeric inputs, apply log(1 + value) and standardize using training statistics. Use a feedforward network with two hidden layers of 64 and 32 units, ReLU activation, Adam, batches of 512 and a maximum of 25 epochs. No internal validation split is used.
4. **Combine predictions.** Average class probabilities from the four unweighted ten-class tree models and the neural network. Each has one vote of equal weight. Apply the same cutoff selection procedure to this average. The weighted variant stays separate to avoid counting LightGBM twice.

## Reading the measures

- **Flagged** is the share of all actual attacks that triggered an alert. The type can be wrong.
- **Right type** is the share of all actual attacks flagged with the correct type. Binary models do not predict a type.
- **Attack macro F1** gives each of the nine attack types equal weight. For each type, F1 balances how many predictions were correct and how many real examples the model found. The JSON also includes a ten-class version that counts normal traffic.
- **False alerts per 1,000** counts how often normal flows were flagged, scaled to a common denominator. Lower is better. Test rates can exceed the validation target.

### When no cutoff works

The unweighted ten-class LightGBM run assigned a rounded attack score of 1.0000 to 276 normal validation flows. The budget allowed 92. Because identical scores stay together, even the highest cutoff would have exceeded the budget. The report records a null cutoff and disables all alerts for this run. Zero false alerts here came at the cost of missing every attack. This finding concerns these settings and this split, and should be revisited on development data before considering deployment.

## Reproduce

Use Python 3.12 and the two original [UNSW-NB15 files](unsw-nb15.md#check-the-files). From the project root in PowerShell, run the following commands. Choose new output names for repeated runs.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-research.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe research_unsw.py --report my-research.json
.\.venv\Scripts\python.exe plot_unsw.py my-research.json my-chart.svg
```

The [training script](../research_unsw.py) records the file hashes, package versions, sample counts, cutoffs and per-type results in [the aggregate report](../unsw-research.json). The [chart generator](../plot_unsw.py) reads only that report. Training runs locally on the CPU. The scripts save aggregate results and leave the existing Android model untouched. Minor numeric differences are possible across hardware and library versions.
