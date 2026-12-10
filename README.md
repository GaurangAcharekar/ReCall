# ReCall

A Windows desktop application for returning to interrupted work. ReCall captures the active window, creates a summary on your device, and connects it with recent activity. No task description is required.

CSE 518 final project by Gaurang Santosh Acharekar, Stony Brook University. The prototype includes activity history, screenshot evidence, task grouping, editable recaps, dark mode, and study instrumentation. Python, Ollama, and model weights are separate dependencies; this repository contains source code and Windows launchers.

## Screenshots

The overview and settings images below show the prototype interface with sample activity. The debugging image comes from a functional walkthrough, not a participant study.

### Activity overview

The overview brings together recent activity, previous context, a suggested next step, and visible changes.

![ReCall activity overview in dark mode](docs/images/overview-dark.png)

<details>
<summary>View the light theme</summary>

![ReCall activity overview in light mode](docs/images/overview-light.png)

</details>

### Capture preferences

Settings include theme selection, capture interval, capture area, and excluded window titles.

<img src="docs/images/settings.png" alt="ReCall settings showing dark mode and capture preferences" width="680">

<details>
<summary>View the Python debugging walkthrough</summary>

The Details view presents an AI-generated recap, suggestions, visible observations, and uncertainty. This example identifies a denominator error, but also includes misleading wording about the terminal output. Generated recaps should be checked against the source screenshot; this image is not an accuracy result.

<img src="docs/images/debugging-details.png" alt="ReCall Details view during a Python average-calculation debugging walkthrough" width="760">

</details>

## First-time setup

1. Install Python 3 for Windows with Tcl/Tk.
2. Install Ollama for Windows: https://ollama.com/download/windows
3. Download this repository using Code → Download ZIP and extract it, or clone it. Open the `ReCall` subfolder containing `Start-ReCall.bat`.
4. Start Ollama and run **Setup-AI.bat** to download `qwen3-vl:4b-instruct`. This one-time download requires internet.
5. Open **Start-ReCall.bat**.
6. Open **Settings → Analysis → Check analysis service**. Wait for the ready status.
7. Select **Capture now**. ReCall hides for 3 seconds so you can switch to your work, captures the active window, and returns while analysis completes.
8. Select **Start capture** for automatic capture, then minimize ReCall and continue working.

No pip packages, account, or API key are required. After setup, analysis works offline. ReCall runs its own Ollama service; you can close the ordinary Ollama app after downloading the model to avoid competing for memory. Capture starts paused on every launch.

## Your activity workspace

| Control | Purpose |
| --- | --- |
| Welcome back | Show the newest activity and its overview. |
| Overview | Read where you left off, the previous activity, one suggested next step, and visible changes. |
| Details | See the full title, activity summary, all suggestions, readable details, evidence, uncertainty, and source information. |
| Timeline | Follow earlier captures assigned to the selected task. |
| Organize task | Move an activity to a task or rename its current task group. |
| View screenshot | Inspect the image and optionally mark regions. |
| Compare captures | View the selected screenshot beside the prior capture used for its analysis, when still retained. |
| Review summary | Rate a summary and optionally correct its content. |
| Ready to continue | Acknowledge readiness; during a study trial, record self-reported readiness time. |

New summaries request short activity names and stable task groups. Grouping is inferred and can be corrected. Unrelated work should be described as a task switch. Long headings fit within the main window; the full title remains in Details.

Screenshot highlights are annotations you draw, not automatic AI evidence boxes. Drag on the selected image, then choose **Save highlights**. **Undo highlight** removes the most recent mark. Images scale to fit; **Open original image** uses your image viewer for full resolution.

Reviewing is optional. The original AI response is retained separately from edits. Corrections and feedback are included when the activity falls within the four recent summaries used for a later analysis. They do not retrain the model. A rating alone does not supply a corrected answer.

Summaries interpret visible screenshots. ReCall cannot know hidden work, intentions, or changes between captures. Confidence is an AI estimate, not a measured accuracy score. Check important details against the source image.

## Settings and capture controls

**Settings → General** contains the dark-mode toggle, capture interval, area, and excluded titles. Dark mode updates immediately and persists after closing Settings or the app. App content follows the chosen theme; operating-system title bars and native dialogs can follow Windows appearance settings.

**Settings → Analysis** contains **Balanced** and **Lightweight** modes, the service check, and the storage folder. Balanced uses `qwen3-vl:4b-instruct`; Lightweight uses `qwen3-vl:2b-instruct`. To install the optional model, run `ollama pull qwen3-vl:2b-instruct` while the ordinary Ollama service is running. Lightweight needs less memory and may miss more detail. Setup instructions are also under **Settings → Help**.

The default area is **Active window**. **Entire desktop** includes all monitors and visible background windows. Exclusions match only the active window title, not every private item on screen. Use **Pause** when you do not want captures.

The default interval is one minute after the previous analysis finishes. Other options are 30 seconds, 2 minutes, and 5 minutes. Only one analysis runs at a time. Automatic capture skips ReCall's foreground window, exact duplicate screens, and matching excluded titles.

**Pause** stops new captures and discards any in-flight result. **Pause for 5 min** resumes automatically after the pause, once cancelled inference finishes. Ordinary Pause cancels a scheduled resume. Opening Settings or Study pauses capture until you restart it. There is no hidden autostart or tray recording.

## Return-to-task study

Study records explicit return trials in **ReCall** and **Without ReCall** conditions.

1. Prepare a task and interruption. For ReCall trials, select the relevant activity before opening Study.
2. Enter a participant code, task label, and condition.
3. Select **Begin return trial** when the participant returns. Timing starts at this action after the displayed view is prepared; it excludes time away and earlier inference.
4. The participant selects **Ready to continue** when ready. This measures self-reported readiness, not verified performance.
5. An observer opens Study and selects **Observer: mark first correct action** when observed. This separate event includes any manual recording delay.
6. Enter errors and usefulness (1–5), if measured, then finish. Leave unmeasured values blank. Use **Abort trial** for an invalid trial.
7. Select **Export study results** to save CSV.

Without ReCall hides activity summaries and history in ReCall and blocks screenshot viewing through the app during the trial. It does not control other applications. Capture and activity changes are blocked during a trial. Each timing event is recorded once; repeated presses do not overwrite it.

CSV includes participant code, task, condition, activity reference, start timestamp, readiness seconds, first-correct-action seconds, errors, usefulness, and status. It contains no screenshot pixels or summary text. Active trials become interrupted after a crash; normal shutdown marks an unfinished trial aborted.

For evaluation, use matched tasks and counterbalance condition order. Measure inference delay and workload separately; Study does not automatically measure these. No participant results or performance improvements are claimed by this package.

## Offline behavior and storage

Inference uses `127.0.0.1:11435`. Proxies and redirects are disabled. ReCall launches Ollama with `OLLAMA_NO_CLOUD=1`, accepts only supported local vision models, and rejects reported remote models. There is no cloud fallback, automatic model download, or web search. An analysis failure is reported and capture pauses.

Data is stored in `%LOCALAPPDATA%\ReCall\automatic`:

- `history.sqlite3`: original summaries, corrections, task groups, and highlights.
- `screenshots`: captured PNGs.
- `settings.json`: capture and appearance preferences.
- `study.sqlite3`: study trial records.
- `local-ai.log`: service diagnostics.

Up to 100 activities from the last 7 days are retained. Pruning occurs at launch and after successful captures. Study records are retained separately. **Delete activity** removes its summary and image; **Clear history** keeps study records and older manual notes. Local files are not encrypted by ReCall. Back up the data folder while the app is closed.

The earlier manual app is available through **Start-Manual-ReCall.bat**. Its data remains separate and is not converted into AI observations.

## Troubleshooting

- Analysis unavailable: open **Settings → Analysis → Check analysis service**. Installation instructions are under Help.
- Missing model: start ordinary Ollama and run Setup-AI.bat, or install the optional Lightweight model.
- Port 11435 in use: close other ReCall instances.
- Slow analysis: close GPU-heavy applications, capture the active window, increase the interval, or try Lightweight mode. The first analysis can be slower while loading the model.
- Tiny, obscured, protected, or off-screen content may be unreadable. Captures contain visible pixels, not the underlying document.

## Validation

Run from the repository root:

```bat
py -3 -m unittest discover -s ReCall -v
```

Or run from the application subfolder:

```bat
py -3 -m unittest discover -v
```

The 30 tests cover local request handling with a fake model service, response validation, screenshot encoding, capture skip/failure behavior, history retention, database migration, original-summary preservation, feedback context, study timing/export/recovery, and the earlier manual store. They do not measure AI accuracy.

Automated tests were rerun successfully on Python 3.12.16 in Linux (30 tests passed). These tests use controlled data and simulated services.

The UI was rendered in a Linux display with fake capture/model adapters. Light/dark rendering, theme persistence, dialogs, and small-window layout were checked. Windows-native capture, Windows scaling, actual model accuracy, GPU speed, and EXE packaging still need on-device testing.

Before your demo, test two related captures, an unrelated task switch, automatic capture, pause/resume, dark-mode restart, comparison, summary correction, and study CSV export. Repeat capture with internet disconnected after setup.

## Code structure

Application code is in [`ReCall/`](ReCall/). Detailed usage is also available in [`ReCall/README.md`](ReCall/README.md).

The repository uses the following modules:

- `desktop.py`: interface, themes, activity tools, and study controls.
- `recall_ai.py`: scheduling, background worker, and result handling. Direct launch opens the updated interface.
- `local_brain.py`: service lifecycle, vision requests, context, and validation.
- `history_store.py`: history, migration, and image retention.
- `study.py`: explicit trial timing and CSV export.
- `window_capture.py`: Windows-native capture and PNG encoding.
- `recall.py`: earlier manual application.

Optional Windows EXE build:

```bat
py -3 -m pip install pyinstaller
py -3 -m PyInstaller --onefile --windowed --name ReCall desktop.py
```

The EXE still requires Ollama and a model.

## Summary response repair

This update fixes rejection of an empty previous activity on the first capture. When history exists but the model cannot identify the previous activity, the app labels it unknown. Empty current activity and title fields still fail validation rather than creating an invented summary. Invalid model JSON or incomplete fields trigger one automatic retry with the same screenshot evidence. Persistent failures identify the missing field and write diagnostic metadata to analysis-errors.log in the storage folder. The retry can increase analysis time; Pause cancels further attempts. The new tests use a fake local model service, so actual model behavior must still be verified on your Windows laptop.

## Evaluation and known limitations

See [evaluation notes](docs/EVALUATION.md) and the [functional demo task](docs/DEMO.md). No participant study has been conducted. The application can misinterpret screenshots or give inconsistent descriptions of changes across captures. Verify recaps against their source images. A successful capture does not establish accurate task inference.
