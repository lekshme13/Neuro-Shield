# A separate benchmark for network flows

The [extended comparison](research.md) builds on this Random Forest baseline. The [ten-class study](ten-class.md) checks conflicting labels and evaluates the four original flow files separately.

[UNSW-NB15 on Kaggle](https://www.kaggle.com/datasets/mrwellsdavid/unsw-nb15) provides labeled network flows. The [UNSW research team](https://research.unsw.edu.au/projects/unsw-nb15-dataset) describes the lab collection, nine attack categories, terms of use and requested citations. Keep the downloaded data outside Git. Use the two partition files for this experiment.

## Fit with Neuro Shield

These CSVs contain 42 input fields, an ID, an attack category and a binary label. They describe network flows using fields such as duration, protocol, traffic volume and connection state. The current model also expects session information such as browser type, IP reputation and failed login counts. These fields are missing here. Filling them with guesses would change the question the model is answering.

The [benchmark](../benchmark_unsw.py) trains two Random Forests. The binary model predicts whether a flow is suspicious. The ten-class model predicts normal traffic or one of nine attack types. Both exclude `id`, `attack_cat` and `label` from the inputs. The existing Android model, its cutoff and the explanation reference apply only to the original nine inputs.

## Check the files

Place the extracted CSVs in `data/unsw-nb15/` and run `python audit_unsw.py` from the project root. The script prints file hashes, counts and overlap. The Kaggle copy checked here has the following counts.

| Kaggle file | Total | Normal | Attack |
|---|---:|---:|---:|
| `UNSW_NB15_testing-set.csv` | 175,341 | 56,000 | 119,341 |
| `UNSW_NB15_training-set.csv` | 82,332 | 37,000 | 45,332 |

The file sizes by row count are reversed relative to the [published training and test counts](https://research.unsw.edu.au/projects/unsw-nb15-dataset). Row counts alone cannot confirm the original split. Preserve the file names and verify the original partitions before claiming a published benchmark result.

After excluding the ID and both labels, 1,302 distinct input patterns appear in both files. These account for 10,279 rows in the larger file and 8,541 in the smaller one. The check compares exact text in each CSV field. Numeric conversion or feature selection may reveal more matches.

## Reproduce the comparison

Install the Python dependencies from `requirements.txt` and run these commands in the project root. The script checks the two input hashes and writes to a new file.

```powershell
python audit_unsw.py
python benchmark_unsw.py --report my-unsw-results.json
```

### Custom split

1. Pool both files. Convert numeric inputs to the precision used by the forest and trim category names. Group rows using all 42 input fields, even when labels conflict.
2. Randomly assign about 60% of the distinct groups to training, 20% to validation and 20% to testing. The seeds are 42 and 43. Groups vary in size, so the percentages of rows differ slightly.
3. Fit one-hot encoding on the training rows only. Use the same 64-tree settings for both models. Keep the raw packet and flow fields supplied in the CSVs. This test assumes those fields are available at scoring time.
4. For binary detection, use the attack score. For ten-class detection, add the nine attack scores together. Only name the highest-scoring attack type when the combined score passes the cutoff.
5. Round to four decimal places. For each model, choose the lowest cutoff that flags at most 5 in 1,000 normal validation flows. Group tied scores together and flag scores equal to the cutoff. A null cutoff means even the highest possible score would exceed the budget.
6. Freeze both cutoffs before measuring the corresponding test results. The validation limit is a target. A new sample can exceed it.

This custom comparison uses a single lab dataset. Grouping reduces leakage from exact duplicates, but related flows can still appear on both sides of a split. Large duplicate groups carry more weight in row-level metrics. The results cannot validate the Android session model or be compared directly with its accuracy.

## Results on held-out flows

The [saved report](../unsw-benchmark.json) covers 257,673 flows with 153,684 distinct input patterns. Of these patterns, 414 carry both normal and attack labels across different rows. The split keeps all copies together and retains the original labels. It assigns 154,369 flows to training, 51,546 to validation and 51,758 to testing.

Both models flagged 92 of 18,421 normal validation flows. The test set contained 18,663 normal flows and 33,095 attacks.

| Test measure | Binary | Ten classes |
| --- | ---: | ---: |
| Cutoff chosen on validation | 0.8302 | 0.8288 |
| False alerts | 91 | 98 |
| False alerts per 1,000 normal flows | 4.88 | 5.25 |
| Attacks flagged | 28,200 | 28,437 |
| Attacks missed | 4,895 | 4,658 |
| Share of attacks flagged (recall) | 85.21% | 85.93% |
| Share of flags that were attacks (precision) | 99.68% | 99.66% |

For a low false-alert goal, start with the binary model. It stayed below the target of 5 false alerts per 1,000 normal flows on this split. The ten-class model caught 237 more attacks at the cost of seven additional false alerts. The difference comes from one split and could change with new traffic. The high share of attacks in this dataset also affects precision.

### How often was the type correct?

The ten-class model both flagged and correctly named 22,795 of 33,095 attacks (68.88%). Its macro F1, which weights all ten classes equally, was 0.450. A correct alert can still have the wrong type.

| True category | Test rows | Binary flagged | Ten-class flagged | Ten-class flagged and named correctly |
| --- | ---: | ---: | ---: | ---: |
| Analysis | 524 | 401 | 405 | 4 |
| Backdoor | 449 | 431 | 435 | 23 |
| DoS | 3,284 | 3,119 | 3,119 | 127 |
| Exploits | 8,843 | 8,265 | 8,312 | 8,085 |
| Fuzzers | 4,896 | 1,156 | 1,279 | 729 |
| Generic | 12,181 | 12,115 | 12,126 | 11,825 |
| Reconnaissance | 2,599 | 2,464 | 2,517 | 1,851 |
| Shellcode | 280 | 214 | 207 | 150 |
| Worms | 39 | 35 | 37 | 1 |

The binary model missed 3,740 Fuzzers flows, accounting for most of its misses. The ten-class model caught 3,119 DoS flows but labeled only 127 correctly. Keep attack names experimental. A useful follow-up is to test class weighting on grouped development folds and measure changes in each category at the same false-alert budget. Use fresh data for any final performance claim after selecting a model.

## Attribution

The [authors' usage and citation instructions](https://research.unsw.edu.au/projects/unsw-nb15-dataset) cover academic research and describe how to request commercial use. Their requested references are listed below in short form.

- Moustafa and Slay (2015), UNSW-NB15 dataset, MilCIS.
- Moustafa and Slay (2016), evaluation of UNSW-NB15 and comparison with KDD99, Information Security Journal.
- Moustafa et al. (2017), geometric area analysis for anomaly detection, IEEE Transactions on Big Data.
- Moustafa et al. (2017), intrusion detection with finite Dirichlet mixture models, Data Analytics and Decision Support for Cybersecurity.
- Sarhan et al. (2020), NetFlow datasets for machine learning in intrusion detection, BDTA.
