# Grounded Paper Translation

Grounded Paper Translation is a portable Skill for scientific paper translation and bilingual reading. It keeps page-aware source anchors, enforces terminology consistency, preserves citations and protected scientific tokens, and validates the requested output contract before marking a task successful.

This repository is the public submission bundle for the Bohrium BUCT AI challenge (Reading 03: Literature Translation).

Current bundle version: `3.2.0`.

## Highlights

- Stable page and block identifiers for source-grounded translation.
- Terminology lock and glossary consistency checks.
- Read-only context batches with compact response templates, context carry-over, and immediate merges.
- A mandatory second semantic pass for each batch before merge.
- Remaining-unit progress reporting and overwrite protection for completed response templates.
- Protected-number, unit, formula, citation, URL/DOI, and cross-reference checks.
- Warning-level checks for added numbers, summary substitution, collapsed sentence boundaries, flattened tables, and missing caption panels.
- Actionable `human-confirmation.md` output for residual semantic risks.
- Contract-aware `result.json` generation and delivery validation.
- Reproducible benchmark scripts and measured regression evidence.
- Graceful partial-result handling under a fixed execution budget.

## Repository layout

```text
.
|-- README.md
`-- submission/
    |-- SKILL.md
    |-- README.md
    |-- scripts/
    |-- references/
    |-- examples/
    |-- benchmarks/
    |-- EVIDENCE.md
    `-- benchmark-evidence.json
```

`submission/` is the portable bundle. It contains no paper-test fixtures, logs, author-machine paths, or generated evaluation outputs.

## Run the smoke test

Python 3.10 or newer is required. The smoke test uses only the Python standard library.

```bash
cd submission
python scripts/smoke_test.py
```

## Run the benchmark

```bash
cd submission
python scripts/run_benchmark.py
```

The authored benchmark is regression evidence for workflow behavior. It is not an official platform score or a claimed model baseline.

See `submission/README.md` for the full input/output contract and `submission/EVIDENCE.md` for the evidence scope.
