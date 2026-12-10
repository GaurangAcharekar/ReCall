# Evaluation status

## Completed software checks

The source suite was rerun on Python 3.12.16 under Linux: **30 tests passed**. Run from the repository root:

```console
python -m unittest discover -s ReCall -v
```

Tests cover response validation, local request handling, context, capture coordination, image encoding, history storage, corrections, database migration, and study timing/export/recovery. Model-service tests use a simulated local service. These results do not measure real model accuracy, Windows GPU performance, or improved task resumption.

A first-capture failure involving an empty previous-activity field was reproduced and repaired. This reproduced the reported symptom; the precise cause of the original user incident was not confirmed.

## Manual debugging walkthrough

A Windows walkthrough used a Python function that divided a sum by `len(scores) - 1`. ReCall captured the activity, reported the visible 120.0 result, and suggested checking the denominator. Successive recaps also contained conflicting change descriptions. This is a functional walkthrough, not a participant trial or an accuracy benchmark. Its observations are qualitative and no improvement in resumption time is claimed.

## Proposed participant evaluation

Compare two matched tasks after a standard interruption, one with ReCall and one without. Counterbalance task assignment and condition order. The primary outcome is time from the return signal to an observer-confirmed first correct action, including reading time. Additional outcomes include predefined errors, self-reported readiness, usefulness, and unsupported recap claims. Establish correctness criteria independently of model suggestions. No participant study has been run.

## Remaining verification

Windows capture, real model output, latency and GPU behavior require verification on the target laptop. Generated summaries can be inconsistent. Software tests and qualitative confidence labels do not establish model accuracy or user benefit.
