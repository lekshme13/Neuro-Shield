# Android verification and profiling

## Verified Android demo

The [GitHub Actions run](https://github.com/lekshme13/Neuro-Shield/actions/runs/51524840252) passed on December 24, 2026, using Flutter 3.50.2 and an Android 15 x86_64 emulator with a Pixel 6 profile. The [tested commit](https://github.com/lekshme13/Neuro-Shield/commit/86bebadf56d8aeb3a34576c1f1014875c753ffbe) uses the bundled Random Forest ONNX model.

The app scored all six demo records. The filter retained the original numbers 2 and 4, both with scores of 0.9900. For record 2, the test checked the three leading factors and the increase of 0.2116 from failed logins. See the [captured screens](screenshots/).

Manual file import, export, airplane mode and physical device performance remain unverified. The separate Python research models are outside the scope of this app test.

## Run in a private GitHub repository

1. Use a **private** repository with Actions enabled. Keep it private while testing. Review [GitHub Actions usage and billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) first. The job runs on a standard Ubuntu runner with a 40-minute timeout. Private runs consume your account's included usage and may incur charges if you exceed it.
2. Place the extracted project files on the default branch. The repository root must contain `.github/workflows/android-demo.yml`, `app/` and `neuro-shield.onnx`. A ZIP uploaded as one file cannot trigger the workflow. The Python and Flutter checks run automatically on push.
3. Open **Actions → Private Android demo → Run workflow**. Select the default branch and click **Run workflow**. See [GitHub's manual run guide](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).
4. Open the run. Confirm that the **demo** job passed and the summary identifies the tested commit. A skipped or cancelled job does not count. Download **neuro-shield-demo** under Artifacts within three days. Review the import, summary, filtered list and explanation screenshots before using them.

The [workflow](../.github/workflows/android-demo.yml) checks the model hash, starts an Android 15 virtual device and runs the [demo test](../app/integration_test/offline_demo_test.dart). The expected result is six records scored, a 0.65 cutoff, records 2 and 4 flagged, and the three largest score changes for record 2. It uploads only the four PNGs. No separate access token or signing key is required. Anyone with read access to the repository may be able to see the run and its artifacts.

If the job fails, open the first failed step. A package or emulator startup error means the app test did not complete. The demo does not test the system file picker, export dialog or airplane mode. Those checks are listed below.

## Verify the app on a local emulator

Install Flutter 3.50.2 and Android SDK Platform 36. Clone the project or extract the complete source ZIP. Open Device Manager in Android Studio, start one Android emulator and wait for its home screen. Open a terminal in the folder containing `README.md` and `neuro-shield.onnx`. Run `flutter doctor -v` to check the Android toolchain. The first build needs internet access to download dependencies.

On Windows, run the [PowerShell check](../check-android.ps1) from that folder.

```powershell
.\check-android.ps1
```

For the GitHub screenshots, run `.\check-android.ps1 -Screenshots` with the emulator in portrait mode. This runs the same test with the Flutter driver. After the test passes, the driver saves four PNGs to `app/build/demo-screens/` showing the import screen, summary, flagged rows and an explanation. Each run replaces those four files. Review them for clipping before adding them to the README. They use only the six built-in demo records.

The script checks the bundled model hash, finds one running Android emulator and runs the [demo test](../app/integration_test/offline_demo_test.dart). A pass requires six records, a 0.65 cutoff, flagged records 2 and 4 and a verified explanation for record 2. Record the emulator model, Android version, Flutter version and test result before publication. The Python two-stage model uses different inputs and runs separately.

If scripts are restricted or you are using another operating system, run the same test manually from `app/`. Use `flutter devices` to find the emulator ID and substitute it for `ANDROID_DEVICE_ID`.

```powershell
flutter pub get --enforce-lockfile
flutter test integration_test/offline_demo_test.dart -d ANDROID_DEVICE_ID
```

To capture the same four screenshots manually from `app/`, use the following command after package setup.

```powershell
flutter drive --no-pub --driver=test_driver/demo.dart --target=integration_test/offline_demo_test.dart --dart-define=DEMO_SCREENSHOTS=true -d ANDROID_DEVICE_ID
```

Run `flutter run -d ANDROID_DEVICE_ID` to check the file picker manually. In a second terminal in `app/`, copy the demo CSV to the emulator. If multiple Android devices are attached, select the same emulator with `adb -s ANDROID_DEVICE_ID`.

```powershell
adb push assets/demo.csv /sdcard/Download/neuro-shield-demo.csv
```

1. Open **Import CSV** and select the copied file from **Downloads**. Check for six records, with records 2 and 4 marked for review.
2. Select **Flagged only**. Check that the list shows **Showing 2 of 6** and only records 2 and 4. The summary should still show six records scanned.
3. Tap **Why flagged?** on record 2. Check for a reference score of 0.1300 and the three largest changes of +0.2116 for failed logins, +0.2067 for login attempts and +0.2050 for IP reputation. Close the sheet. Check that record 4 shows failed logins, IP reputation and browser.
4. Tap **Export CSV** and cancel. Check that the filtered list remains. Save again to Downloads and open the CSV. It should contain a header and records 2 and 4, with scores of 0.9900, flags set to true, a cutoff of 0.65 and the SHA-256 hash of the bundled model. Check for the absence of raw session fields.
5. Open **CSV order** and select **Highest score**. Both flagged records score 0.9900, so record 2 stays ahead of record 4. Tap **All records** and export again. Check that the exported order is 2, 4, 6, 5, 1, 3.
6. Switch back to **CSV order**. Check that the records run from 1 through 6. Record 1 is the first data row after the header.
7. Enable airplane mode and repeat **Try Demo**, the import, explanation and save using local storage. Each run should start with **All records** in **CSV order** and report the same counts.
8. Once the device run passes, capture the opening screen and the results or record a short demo using the built-in examples.

## Compare speed on a physical Android phone

Use the included `neuro-shield-compact.onnx` for profiling. To reproduce the export in the project root with the Python environment from the README, choose a new output filename.

```powershell
.\.venv\Scripts\python.exe export_model.py cybersecurity_intrusion_data.csv --variant compact --output my-compact-model.onnx
```

From `app/`, run `flutter run --profile -d ANDROID_DEVICE_ID` for the bundled baseline. For the compact build, stop that run and set the Gradle model path in the same PowerShell session before launching again.

```powershell
$env:ORG_GRADLE_PROJECT_neuroShieldModel = (Resolve-Path ../neuro-shield-compact.onnx).Path
flutter run --profile -d ANDROID_DEVICE_ID
```

After the comparison, clear the build override with `Remove-Item Env:ORG_GRADLE_PROJECT_neuroShieldModel` in that PowerShell session.

Use Android Studio’s [system trace](https://developer.android.com/studio/profile/cpu-profiler) to measure `NeuroShield.modelLoad` on the first run and `NeuroShield.score` on later runs. Use the same phone and local CSV for both builds. Record the phone, Android version, row count, first model load time, and median scoring time across ten runs. Use the default baseline build for the six-record demo test above. The compact build uses the same app interface and is available for profiling.
