# Measured regression evidence

This page records the reproducible local regression result for version `3.4.0`. It is method evidence only.

## What was measured

The benchmark compares authored failure-mode controls with source-grounded corrected
translations. Both conditions use the same source units, glossary, required-unit IDs,
and measurement code from `scripts/build_evidence_report.py`.

Run it from the submission root:

```bash
python3 scripts/run_benchmark.py --root benchmarks --out benchmark-evidence.json
```

`benchmark-evidence.json` is the machine-readable output from this command.

## Aggregate result

| Metric | Authored failure control | Corrected workflow | Delta |
|---|---:|---:|---:|
| Confirmed-glossary consistency | 0.6667 | 1.0000 | +0.3333 |
| Protected-token retention | 0.4081 | 1.0000 | +0.5919 |

Across three authored cases, the corrected workflow retained all measured protected
tokens: `23/23` aggregate occurrences. The aggregate consists of numbers, units,
math, citations, cross-references, and URL/DOI evidence.

## Case results

| Case | Failure mode | Glossary before/after | Protected tokens before/after |
|---|---|---|---|
| `terminology` | Terminology drift and dropped citation | 0.0000 / 1.0000 | 0.6667 / 1.0000 |
| `evidence` | Lost count, unit, table/figure/equation identifier, and DOI | 1.0000 / 1.0000 | 0.3077 / 1.0000 |
| `relations` | Reversed negation, strengthened hedging, omitted exception | 1.0000 / 1.0000 | 0.2500 / 1.0000 |

The `evidence` case also verifies URL/DOI extraction after English terminal punctuation
is replaced by Chinese punctuation. This prevents a preserved link from being marked
as missing merely because the sentence punctuation changed.

## What the result supports

The result supports these implementation claims:

- confirmed glossary targets are enforced across units;
- numbers, units, equations, citation markers, cross-references, and URL/DOI values
  are checked as preserved occurrences;
- compact response files merge by stable unit ID, default omitted status to translated,
  and report an incomplete count until every required unit is merged;
- v2 batch responses require a completed same-batch semantic review before merge;
- regression checks detect added numbers, summary substitution, table flattening,
  and missing caption panels;
- the production evidence report and regression runner use the same metric logic;
- all measured corrected outputs pass the declared acceptance checks.

The following cost and delivery safeguards are covered by `scripts/smoke_test.py`
(additional checks beyond the benchmark), not by the benchmark metrics above:

- the batch planner sizes batches to the largest value that still fits one response and
  reports `projected_batches`, `projected_requests`, and `within_budget` for the actual
  document instead of assuming the 64-request budget is sufficient;
- a 200-unit paper is planned as 9 batches with a projected request count inside the
  budget, where a fixed 8-unit batch would have needed 25 batches;
- `finalize_case.py --checkpoint` ships an honest `partial` `result.json` when the
  translation is still incomplete, so an interrupted run is not an empty delivery.
- preparation, initialization, batch planning, merge, progress, quality, and finalization
  refresh `job-state.json` and `resume-brief.md` without a separate model request;
- editing a validated translation invalidates the old quality and delivery evidence;
- changing the source identity moves the state to `stale_source` and blocks reuse of
  the old translation as current evidence.

## Limitations

- The failure controls are authored regression fixtures, not outputs from a baseline
  model run.
- The corrected files are authored controls for deterministic testing, not hidden-case
  answers.
- The numbers above are not official Bohrium scores.
- The result does not claim a time or request saving because no matched run-time
  metadata is included.
- The platform's fixed three-case comparison and three repetitions remain the only
  valid source of an official performance comparison.

## Reproduce from scratch

From `submission/`:

```bash
python3 scripts/run_benchmark.py --root benchmarks --out benchmark-evidence.json
python3 scripts/smoke_test.py
python3 scripts/check_bundle.py --root .
```
