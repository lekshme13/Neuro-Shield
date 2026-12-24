# Neuro Shield

Neuro Shield helps people review saved network traffic for signs of an attack. I rebuilt my M.Sc. project around two questions. Can a phone flag suspicious sessions offline? Can a model also tell nine types of attack apart?

| Component | What it does | How to explore it |
| --- | --- | --- |
| Android prototype | Flutter and Kotlin run a Random Forest through ONNX Runtime. Import a CSV, filter and sort scores, explain a flag or export a report. | [Try the demo](#try-the-android-app) · [Model card](MODEL_CARD.md) |
| Python research | Two XGBoost models first flag suspicious flows and then identify an attack type. The study compares later traffic with a mixed sample. | [Results and code](docs/two-stage.md) · [Chart](docs/two-stage.svg) |

The Android app uses nine session fields and returns a review flag. The research model uses 41 flow fields and runs separately in Python. Both work on saved records. No live network monitoring is included.

## Android demo

The [Android 15 emulator test](https://github.com/lekshme13/Neuro-Shield/actions/runs/51524840252) passed. The app scored six sessions, flagged records 2 and 4 at a cutoff of 0.65 and explained why record 2 was flagged. The screenshots below came from that run.

| Import or try the demo | Review scores | Filter flagged rows | Explain record 2 |
| :---: | :---: | :---: | :---: |
| <img src="docs/screenshots/01-import.png" width="210" alt="Opening screen with Import CSV and Try Demo"> | <img src="docs/screenshots/02-summary.png" width="210" alt="Six sessions scanned and two flagged"> | <img src="docs/screenshots/03-flagged.png" width="210" alt="Filtered list showing records 2 and 4"> | <img src="docs/screenshots/04-explanation.png" width="210" alt="Failed logins, login attempts and IP reputation raised the score for record 2"> |

[Run the demo](#try-the-android-app) · [Browse the app source](app/lib/) · [See test coverage](docs/android-validation.md) · [Explore the research](docs/two-stage.md)

## Does a second model improve attack identification?

On 1,452,842 later UNSW-NB15 flows, the two-stage model improved recall for **seven of nine attack types**. Backdoor recall rose from 3.45% to 51.75%, but only 4.82% of the model's Backdoor predictions were correct. Fuzzers recall fell from 68.96% to 22.69%.

| February capture | Exact ten-class accuracy | Mean recall across nine attack types | False alerts per 1,000 normal | Attacks missed |
| --- | ---: | ---: | ---: | ---: |
| One XGBoost model | 96.41% | 46.19% | 12.75 | 6,128 |
| Two stages, weighted with extra data, cutoff 0.90 | **95.95%** | **54.56%** | **4.45** | 15,732 |

The 0.90 cutoff reduced false alerts at the cost of missing more attacks. We explored this cutoff after reviewing earlier results. A fresh capture is needed to check whether the gains hold.

![Recall for each attack type before and after the two-stage change](docs/two-stage.svg)

[Read the two-stage study](docs/two-stage.md) · [Inspect all confusion matrices](two-stage-results.json) · [Score a flow sample](docs/two-stage.md#score-a-sample)

## How well did the one-stage baseline perform?

On the full UNSW-NB15 flow files, **XGBoost with port groups reached 96.41% exact accuracy on a later capture**. It correctly classified 1,400,709 of 1,452,842 February flows after training on a sample of January traffic. The model had to name the right category, including normal traffic. The test used all ten classes.

| Full-file test | Accuracy without ports | Accuracy with port groups | Mean recall across classes with ports |
| --- | ---: | ---: | ---: |
| Grouped split | 98.05% | 98.13% | 56.30% |
| Later capture | 95.98% | 96.41% | 51.44% |

The model classified common traffic much more reliably than rare attack types. The two-stage study above uses the same test rows.

[Read the ten-class study](docs/ten-class.md) · [View the category chart](docs/class-recall.svg) · [Inspect the confusion matrices](full-results.json)

## What changes when we prioritize fewer false alerts?

We compared 11 Python model configurations on 51,758 held-out UNSW-NB15 flows. Each model had the same target of at most five false alerts per 1,000 normal validation flows. These four test results show the trade-off between spotting an attack and naming its type.

| Model | Attacks flagged | Flagged with correct type | False alerts per 1,000 normal flows |
| --- | ---: | ---: | ---: |
| Random Forest, binary baseline | 85.21% | — | 4.88 |
| XGBoost, binary | 85.00% | — | 3.80 |
| XGBoost, ten classes | 85.55% | **68.98%** | 4.13 |
| Weighted LightGBM, ten classes | **86.11%** | 67.66% | 4.02 |

Weighted LightGBM caught 298 more attacks than the binary baseline with 16 fewer false alerts. Ten-class XGBoost correctly named 437 more attacks than weighted LightGBM. The Android app still uses its original session model.

![Detection, correct attack types and false alerts for all eleven configurations](docs/unsw-comparison.svg)

[Technical report and reproduction steps](docs/research.md) · [Dataset and split](docs/unsw-nb15.md) · [Per-category results](unsw-research.json)

## Try the Android app

**Without Android Studio**, follow the [cloud test guide](docs/android-validation.md#run-in-a-private-github-repository) in a private copy of this repository. The emulator workflow runs manually and skips public repositories.

For the automated check, start one Android emulator and run `.\check-android.ps1` from the project folder in PowerShell. Add `-Screenshots` to save the four demo screens after a successful run. See [Android verification](docs/android-validation.md) for setup and manual commands.

Keep `app/` and `neuro-shield.onnx` together in this project folder. Use [Flutter 3.50.2](https://docs.flutter.dev/install/archive) and [Android Studio with Android SDK Platform 36](https://docs.flutter.dev/platform-integration/android/setup). Start an Android emulator, then run these commands from the project folder.

```powershell
cd app
flutter pub get --enforce-lockfile
flutter run
```

Tap **Try Demo**. The expected result for the bundled 100-tree model is **6 records scanned, 2 flagged for review**, with a cutoff of **0.65**. Tap **Import CSV** to score a file with the same [input format](#step-3--package-the-model-for-offline-use).

Each analysis starts with **All records** in **CSV order**. Choose **Flagged only** to see records 2 and 4 in the demo. Open **CSV order** and choose **Highest score** to sort either view. Equal scores stay in CSV order. Record 1 is the first data row after the header. The record numbers and full-file summary stay the same as you change views.

Tap **Export CSV** to save every record in the current view, including rows below the screen. The report keeps the filter, sort order and original record numbers. It includes `record`, `score`, `flagged`, `cutoff` and `model_sha256`. The last column identifies the exact ONNX file. Input values and file names stay out of the report. Choose a local folder such as Downloads in the [Android file picker](https://developer.android.com/training/data-storage/shared/documents-files/) to keep the file on the device. Treat exported scores as sensitive.

Tap **Why flagged?** on a flagged record to see the three largest score changes. For demo record 2, failed logins, login attempts and IP reputation have the largest effects. The [explanation method](MODEL_CARD.md#how-the-app-explains-a-flag) describes the comparison and its limits.

The [Android test and profiling guide](docs/android-validation.md) covers the remaining manual checks for CSV import, export and airplane mode.

## Step 1 · Train and evaluate both models

1. Install Python 3.12 and open PowerShell in this project folder.
2. Download and unzip the [Cybersecurity Intrusion Detection Dataset](https://www.kaggle.com/datasets/dnkumars/cybersecurity-intrusion-detection-dataset). Place `cybersecurity_intrusion_data.csv` beside `train.py`. Its 9,537 records and column names match the thesis slides. The input CSV is excluded from Git by default.
3. Create an isolated Python environment, install the packages, and run the comparison.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe train.py cybersecurity_intrusion_data.csv --report my-baseline.json
```

On macOS or Linux, use `python3.12` for the first command and `.venv/bin/python` for the next two. Choose a new report filename for each run. Omit `--report` to print the results without saving a file.

## How the comparison works

- Both models use the same held-out set. It comes from one fold of a seeded five-fold split. The split keeps identical feature rows together, even if they have different session IDs. The session ID itself is excluded from the model inputs.
- The pipeline learns scaling, category encoding, and PCA from the training set. PCA keeps at least 95% of the variance in the transformed training features. The baseline uses the original class balance.
- The JSON report records the source file hash, split sizes, detection metrics, and confusion counts. A false positive is a normal session flagged as an attack. A false negative is an attack the model missed.

## Step 1 results

| Model | Inputs to the classifier | Accuracy | False alerts | Missed attacks |
| --- | ---: | ---: | ---: | ---: |
| Random Forest | 17 | 89.5% | 5 | 196 |
| PCA + Random Forest | 10 | 83.9% | 81 | 227 |

Both models saw the same 1,908 test records. PCA retained 95.17% of the training variance. Random Forest had fewer false alerts and missed fewer attacks on this split.

[`baseline.json`](baseline.json) contains the full results from this rebuild. The input fields describe network sessions. Android permission activity and performance on a phone require separate tests.

## Step 2 · Compare alert thresholds

An alert fires when the model score meets or exceeds the threshold. Lower thresholds generally flag more attacks and more normal sessions. To compare the options, run the same Random Forest on five validation folds drawn from the Step 1 training records. Each record is scored by a model that was trained without that record or any identical input. The Step 1 test records are excluded from this comparison.

```powershell
.\.venv\Scripts\python.exe train.py cybersecurity_intrusion_data.csv --compare-thresholds --report my-thresholds.json
```

| Alert threshold | False alerts out of 4,218 normal sessions | Missed attacks out of 3,411 attack records |
| ---: | ---: | ---: |
| 0.40 | 149 | 786 |
| 0.55 | 11 | 812 |
| 0.65 | 0 | 822 |

[`alert-thresholds.json`](alert-thresholds.json) covers thresholds from 0.05 to 0.95. These results help choose a cutoff for the offline Flutter demo. They describe validation on this dataset. Evaluating the chosen threshold on fresh data is a separate step.

## Step 3 · Package the model for offline use

The Android app uses the same bundled model for imported CSV files and the built-in demo.

The [ONNX model](neuro-shield.onnx) includes numeric scaling, category encoding, and the Random Forest. To rebuild it from the labeled dataset, run these commands with the same Python environment as in Step 1.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-export.txt
.\.venv\Scripts\python.exe export_model.py cybersecurity_intrusion_data.csv --output my-model.onnx
```

The export checks Python and ONNX scores on the 1,908 Step 1 test records. It also verifies that both runtimes produce the same flags at each proposed app cutoff after rounding scores to four decimal places. The Android build still needs its own on-device check.

The model expects these nine feature columns in an imported CSV. Include `attack_detected` when training or evaluating a model. The Android file picker accepts UTF-8 CSV data up to 2 MiB and 5,000 records. The app validates the file and keeps the imported content in memory during analysis.

```csv
network_packet_size,login_attempts,session_duration,ip_reputation_score,failed_logins,unusual_time_access,protocol_type,encryption_used,browser_type
```

## Step 4 · Compare model size and detection

| Model | ONNX file size | False alerts out of 4,218 normal records | Missed attacks out of 3,411 attack records |
| --- | ---: | ---: | ---: |
| 100 trees, minimum leaf size 1 | 8.09 MB | 21 | 811 |
| 40 trees, minimum leaf size 2 | 2.29 MB | 21 | 814 |

The benchmark uses five validation folds within the training split. It selects a cutoff for each model under the same 0.5% false-alert limit. The two exports matched Python scores within `0.000001` on the 1,908 held-out records used to check conversion. The [benchmark report](compact-benchmark.json) records sizes in bytes, cutoffs, and counts. Android speed requires a phone measurement. The app uses the 100-tree model with its 0.65 cutoff. The [40-tree candidate](neuro-shield-compact.onnx) is available for profiling.

Run the benchmark from the project folder after installing `requirements-export.txt` in Step 3.

```powershell
.\.venv\Scripts\python.exe benchmark_models.py cybersecurity_intrusion_data.csv --report my-benchmark.json
```

To evaluate on fresh labeled data, add `--external-csv path/to/independent.csv`. Use the same columns and labels. The benchmark uses the cutoffs chosen on the original training data and rejects exact feature rows shared with the original dataset. An independent evaluation is pending.

To reproduce the separate network flow experiment, see the [UNSW-NB15 setup](docs/unsw-nb15.md#check-the-files). Its fields differ from this app's inputs.

## Run the project checks

Run `python -m unittest discover -s tests -v` from the project folder in the Python environment, and `flutter analyze` and `flutter test` from `app/`. [GitHub Actions](.github/workflows/checks.yml) runs these checks on pushes and pull requests using synthetic examples. The [device test](docs/android-validation.md) exercises the native Android model separately.
