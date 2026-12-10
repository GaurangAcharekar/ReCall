# Functional demonstration: resume a debugging task

1. Open the following file in VS Code and run it:

```python
def calculate_average(scores):
    total = 0
    for score in scores:
        total += score
    return total / (len(scores) - 1)

scores = [70, 80, 90]
print("Average:", calculate_average(scores))
```

2. Enable capture in ReCall. Keep the code and terminal output visible. The buggy output is 120.0; the expected average is 80.0.
3. Take a capture while investigating the denominator.
4. Switch to an unrelated task for two minutes.
5. Return to ReCall, select the debugging activity, and verify the recap against its source screenshot.
6. Change the denominator to `len(scores)`, save, and rerun. Confirm `Average: 80.0`.
7. Capture again and check whether the recap accurately distinguishes the old and new state. Record incorrect or contradictory claims.

This demonstrates the workflow. It is not a controlled participant evaluation.
