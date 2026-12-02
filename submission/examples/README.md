# Illustrative example

These files are a synthetic interface demonstration. They are not a formal competition case, not a hidden-case answer, and not a benchmark result.

- `mini-paper.txt`: short synthetic scientific text.
- `illustrative-case.json`: minimal case metadata with an evidence-bearing output contract.
- `illustrative-contract-results.json`: synthetic contract values used only by the smoke test.
- `illustrative-translation.json`: complete synthetic unit mapping with a basis for each unit.
- `illustrative-glossary.json`: one confirmed terminology entry.
- `illustrative-task.md`: one synthetic task, a complete invocation sequence, and an explicitly labelled sample output.
- `illustrative-result.json`: the complete synthetic result object referenced by that task; it is not a formal case result.

The smoke test copies the source into an isolated directory, prepares and audits the case, initializes and batches translation work, requires the v2 semantic-review record, merges a source-preserving batch flow, finalizes the deliverables, and runs negative checks for a missing citation, changed or added number, summary substitution, table flattening, a lost caption panel, missing basis, empty non-translatable text, source-preserving prose, and missing contract fields. It also checks automatic reference/equation preservation and the published bundle limits.

The same test verifies that `job-state.json` advances from `prepared` to `complete`, that a post-validation translation edit invalidates old quality and delivery evidence, and that a changed source identity moves the state to `stale_source`.

Run from the Skill root:

```bash
python3 scripts/smoke_test.py
```

The example intentionally demonstrates schemas and failure gates. It is not evidence of performance on the official fixed cases.

For one input, the complete prepare/init/batch/merge/finalize call, and an explicitly labelled output, open [illustrative-task.md](illustrative-task.md). The abbreviated sample in that document and the full synthetic object in `illustrative-result.json` are illustrative only.
