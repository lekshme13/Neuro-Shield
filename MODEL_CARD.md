# Neuro Shield model card

## Intended use

Neuro Shield is an M.Sc. project rebuild and portfolio prototype for reviewing saved network session records. The Android app scores supported CSV files offline. It flags rows for human review when their model score reaches 0.65. The results describe each supplied record and can include missed attacks and false alerts.

## Data and model

The source is dnkumars’s [Cybersecurity Intrusion Detection Dataset](https://www.kaggle.com/datasets/dnkumars/cybersecurity-intrusion-detection-dataset). Kaggle lists the dataset license as MIT. The project snapshot contains 9,537 labeled session records, including 5,273 normal records and 4,264 attack records. The [input schema](README.md#step-3--package-the-model-for-offline-use) describes the nine fields used at scoring time. The model scales numeric fields, encodes categorical fields, and scores the result with a Random Forest.

The bundled export uses 100 trees. The compact candidate uses 40 trees and a minimum leaf size of two. The training scripts keep identical feature rows together when splitting the data. The dataset file hash and split seed appear in the saved reports.

## Evaluation

| Evaluation | Result |
| --- | --- |
| Original comparison on 1,908 held-out records | Random Forest had 89.5% accuracy, 5 false alerts, and 196 missed attacks at its default decision rule. The PCA version had 83.9% accuracy. |
| Shipped cutoff of 0.65 on five validation folds | 0 false alerts among 4,218 normal records and 822 missed attacks among 3,411 attack records. |
| Compact comparison at a common 0.5% false-alert limit | The 100-tree model missed 811 attack records and the 40-tree candidate missed 814. Both raised 21 false alerts. |
| Python-to-ONNX conversion | Both exported models matched Python’s flag decisions at the three checked cutoffs on 1,908 records. |

See the [original comparison](baseline.json), [cutoff study](alert-thresholds.json), and [compact benchmark](compact-benchmark.json).

## How the app explains a flag

The app calculates [baseline Shapley values](https://proceedings.mlr.press/v119/sundararajan20b.html) on demand. It builds one reference session using the median of each numeric field and the most common value of each category across 4,218 training records labeled normal. The bundled model gives this reference a score of 0.1300.

For each of the nine fields, the app can use either the selected record's value or the reference value. It scores all 512 combinations in one batch on the device. Each contribution averages the score change from adding a field across all possible field orders. The reference score plus the nine contributions equals the selected score at the app's four-decimal scoring precision. The app shows the three largest contributions by absolute size. These three alone may only explain part of the difference.

For example, demo record 2 scores 0.9900. Failed logins contribute about +0.2116, login attempts +0.2067 and IP reputation +0.2050. The results depend on the chosen reference. Some combinations can be unrealistic. These values explain the model's behavior and cannot establish what caused an incident. The app keeps parsed inputs in memory while reviewing a file. The report excludes those inputs.

To check the training reference and replay the demo, install `requirements-export.txt` and run `python verify_explanations.py cybersecurity_intrusion_data.csv`. The Python tests check saved demo scores against ONNX. The Flutter tests check all 512 combinations and all nine contributions for both flagged demo records using those scores.

## Limitations

The results come from one labeled dataset. Evaluation on independently collected sessions and Android performance measurements are pending. The app checks saved session records with the expected fields. Live monitoring and Android permission activity are outside its scope. The measured false-alert counts depend on the dataset and cutoff.
