# Can Neuro Shield exceed 95% ten-class accuracy?

Each row gets one prediction. It must be normal traffic or the correct one of the nine attack categories. Flagging a DoS example as an attack but naming it Exploits is an error. Our metric is the number of exactly correct labels divided by the number of test rows.

**Yes, on the full UNSW-NB15 files.** The strongest of the two full-file variants used XGBoost with port groups. It reached 98.13% on the grouped test and 96.41% on later traffic. The original 42-input test remains a separate benchmark with a lower ceiling.

## Full-file results

| Test | Inputs | Correct / total | Exact accuracy | Mean class recall | Macro F1 | False alerts per 1,000 normal |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Grouped | Without ports | 494,022 / 503,839 | 98.05% | 53.72% | 0.558 | 3.27 |
| Grouped | Port groups | 494,416 / 503,839 | 98.13% | 56.30% | 0.588 | 2.87 |
| Later capture | Without ports | 1,394,409 / 1,452,842 | 95.98% | 47.76% | 0.463 | 13.24 |
| Later capture | Port groups | 1,400,709 / 1,452,842 | 96.41% | 51.44% | 0.511 | 12.75 |

![Fraction of each class named correctly across the four runs](class-recall.svg)

### Interpreting the result

Normal traffic made up 88.07% of the grouped test and 79.41% of the later capture. Predicting normal every time would score those percentages. Mean class recall averages the ten per-class correct rates with equal weight. Macro F1 also accounts for incorrect assignments to each class.

On the later capture, port groups produced 6,300 more correct labels and 571 fewer false alerts. This model correctly named 87.49% of true attacks. Results varied widely. It correctly labeled 204,681 of 207,959 Generic attacks, 16 of 2,151 Analysis attacks and 62 of 1,795 Backdoor attacks. There were only six Worms examples in the chronological training sample.

The class mix matters. As a sensitivity check, multiplying each later-capture class recall by its share in the original 51,758-row test and summing gives **84.11%** for the model with ports. This estimate reweights the February results. The original test rows were never scored with this model. The 96.41% result should always be presented with the dataset, testing method and class-level results.

### Recommendation for the app

The model produced 14,705 false alerts on 1,153,774 normal February flows, exceeding the target of five per 1,000. The [two-stage follow-up](two-stage.md) reduced false alerts and improved recall for seven attack types. It also missed more attacks. Keep both results as research benchmarks and test the proposed cutoff on a fresh capture before considering phone integration. The current phone model accepts a different input format.

## Original 42-input benchmark

The earlier [model comparison](research.md) measured detection and attack naming separately. Ten-class XGBoost correctly labeled 18,586 normal flows and 22,828 attacks. That gives **80.01%** exact accuracy on 51,758 test rows.

### Why another model alone cannot reach 95% on these rows

A deterministic model using the same 42 fields must return the same answer for identical inputs. Suppose a pattern appears six times with label A and four times with label B. Even if we know all ten true labels in advance, the best single answer for this pattern gets six right. Summing the largest label count for each distinct pattern gives an optimistic upper bound. This calculation uses the true labels for diagnosis only.

| Rows examined | Distinct patterns | Patterns with conflicting labels | Minimum errors | Upper bound |
| --- | ---: | ---: | ---: | ---: |
| Original pooled files, 257,673 rows | 153,684 | 2,445 | 22,191 | 91.39% |
| Original test split, 51,758 rows | 30,737 | 485 | 4,418 | 91.46% |

The [label audit](../audit_labels.py) compares complete tuples of the 42 raw fields. On the pooled files, the same counts hold after numeric conversion. No record ID, file position or target column is an input. The bound applies only to these records and these inputs. Moving disputed examples out of the test set would change the benchmark.

### Stability on the development data

We reserved the original 51,758 test rows and divided the other 205,915 rows into three folds by input group. In each run we divided the remaining groups into training and calibration sets in an 80/20 ratio. We chose the cutoff using normal calibration examples. We then pooled the held-out predictions, with each development record evaluated once. The attack detection column credits any alert on a true attack.

| Model | Calibration target per 1,000 normal | Actual false alerts per 1,000 normal | Attack detection | Ten-class accuracy |
| --- | ---: | ---: | ---: | ---: |
| Binary XGBoost | 5 | 5.17 | 85.40% | — |
| Ten-class XGBoost | 5 | 4.44 | 85.53% | 79.96% |
| Weighted LightGBM | 5 | 4.59 | 85.90% | 78.83% |
| Binary XGBoost | 3 | 2.82 | 83.20% | — |
| Ten-class XGBoost | 3 | 2.78 | 83.93% | 79.22% |
| Weighted LightGBM | 3 | 3.12 | 84.43% | 78.14% |

See [results by fold](../flow-validation.json). The three-fold results describe the shortlist after earlier exploratory work on the same collection.

## Separate study on the full flow files

We downloaded the four original flow files from the same [Kaggle mirror](https://www.kaggle.com/datasets/mrwellsdavid/unsw-nb15) used for the smaller benchmark. [UNSW describes the collection](https://research.unsw.edu.au/projects/unsw-nb15-dataset) and the [dataset notes list the requested citations](unsw-nb15.md#attribution). The full files overlap the original benchmark's source. They cannot serve as independent validation of the earlier model.

- The archive contained one repeated record at each of three file boundaries. After verifying and counting each boundary record once, 2,540,044 rows remained. We kept all ten categories, trimmed whitespace and standardized Backdoors to Backdoor. Empty category values must have the normal binary label.
- Both variants exclude addresses, raw TCP sequence numbers, timestamps, record IDs and target columns. Start time only determines the capture period. Three optional HTTP and FTP counters use zero for blanks, a simplifying assumption. Other vocabulary is learned on training data only.
- The richer variant adds source and destination port information. It keeps ports 0 through 1023, groups the remaining ports into two ranges divided at 49152 and marks invalid entries separately. This limits the ability to memorize ephemeral values. Port use can still be specific to the collection.
- XGBoost uses 100 rounds, depth 6, learning rate 0.1 and seed 42. We sample 300,000 training rows without replacement from the eligible pool for each split. The paired variants see the same train and test rows. Predictions use the most likely of the ten classes directly. This differs from the original low-alert cutoff rule. The full-file results do not by themselves measure the benefit of adding ports to the original benchmark.
- **Grouped test.** A deterministic hash of the common inputs assigns approximately one fifth of the distinct patterns to testing. The same pattern stays in one partition even when its ports vary.
- **Later-capture test.** Train on the January capture, excluding any common input pattern seen in the February capture. Evaluate the entire February capture. The two tests answer different questions, and their rows may overlap.

The chronological run is the more useful check for a future app because it asks whether decisions hold up on later traffic. It still represents one lab. The full files also contain rolling connection counts calculated by the dataset authors. Live use would require a separate check that these values are available when scoring a new flow.

## Reproduction

Install [the research dependencies](../requirements-research.txt) using Python 3.12. Follow the [original benchmark setup](unsw-nb15.md#check-the-files). Save the unmodified Kaggle archive as `data/unsw-nb15/flows.zip`. Run the following commands in the project environment. Each report path must be new.

```powershell
python audit_labels.py
python validate_flows.py --report my-flow-validation.json
python benchmark_full.py data/unsw-nb15/flows.zip --report my-full-results.json
python plot_classes.py my-full-results.json my-class-recall.svg
```

The [full-file code](../benchmark_full.py) reads the four CSV files directly from the archive. Its [report](../full-results.json) records hashes, class counts, confusion matrices and per-category results. The source package excludes raw data. The experiment leaves the Android session classifier unchanged.
