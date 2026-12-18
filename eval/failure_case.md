# Failure case: the model dismissed a real crash

## What went wrong
Case `click-2336` reports that tab completion ends with `KeyError: 'name'`. Gemma 3 4B
labelled it `not_a_bug`. The router sends that category straight to `draft`, so the agent
never searched the code and the report had `target_file: null`.

Path before the fix: `classify -> draft`

## Why it matters
A wrong label in the first step ended the whole run, and the retry could not help because it
comes later in the graph. Dropping a real bug costs more than one unnecessary search.

## The fix
`classify` in `src/agent/graph.py` now checks the label. If the model says `not_a_bug`, but the
report names an exception or contains a traceback, the category becomes `crash` and the code
is searched. The run also stores a warning, so the correction is visible.
Test: `test_named_exception_is_never_dismissed` in `tests/test_agent.py`.

## Before and after
`gemma3:4b`, the 15 short reports in `dataset.json`, retry switched on:

| | Before | After |
|---|---|---|
| Right file is among the candidates | 80.0% (12/15) | 86.7% (13/15) |
| Right file is chosen | 46.7% (7/15) | 53.3% (8/15) |
| Real bugs dismissed as `not_a_bug` | 2 | 1 |

Runs: `llm-20261217-231301` (before) and `llm-20261217-231845` (after).
The gain is one case, so it shows that this failure is fixed, not a general improvement.

## Effect of the retry
Same model and code, with `--no-retry` (run `llm-noretry-20261217-232211`):

| | No retry | With retry |
|---|---|---|
| Right file is among the candidates | 60.0% (9/15) | 86.7% (13/15) |
| Right file is chosen | 40.0% (6/15) | 53.3% (8/15) |

On the original GitHub issues, the retry raised the first row from 80.0% (12/15) to 100%
(15/15), but the second row stayed at 66.7% (10/15).

## Traces
TODO: add the Langfuse screenshots of `click-2336` before and after the fix.

## What is still weak
- `click-2500` is still dismissed. It names no exception and reads like a feature request.
- In 5 cases the right file was found, but the model chose another one. The same is true for
  5 of the original issues, so the final choice is now the weakest step.
- The search was tuned while looking at these cases, so expect lower numbers on new bugs.