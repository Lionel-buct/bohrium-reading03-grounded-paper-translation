# Grounded Paper Translation Skill

A portable scientific-translation workflow built for the Bohrium reading challenge. It turns an actual PDF, DOCX, or text paper into page-aware bilingual translation artifacts with controlled terminology, context-carrying long-document batches, same-batch semantic review, protected scientific tokens, case-contract validation, and measured evidence.

Version: `3.4.0`

## What problem it solves

A general-purpose agent may produce fluent prose while dropping a citation, changing a unit, skipping a caption, or using two translations for one technical term. This Skill makes those failures visible and blocking:

- stable page/block source IDs;
- one confirmed target per glossary term;
- per-segment translation basis;
- batch translation with surrounding context;
- a mandatory second semantic pass over each batch before merge;
- warnings for added numbers, summary substitution, collapsed sentence boundaries, flattened tables, and missing caption panels;
- number, unit, formula, citation, URL/DOI, and cross-reference checks;
- low-cost verbatim preservation of bibliographic entries and pure equations;
- all case-specific `output_contract` fields merged at the top level of `result.json`;
- `success` only after quality, contract, evidence, and delivery gates pass;
- persistent `job-state.json` and `resume-brief.md` for cross-session recovery;
- hash-linked evidence invalidation when the source, translation, result, or contract changes;
- objective quality metrics and optional fair baseline comparison without fabricated scores.

## Runtime requirements

- Python 3.10 or newer.
- `pdftotext` from Poppler for PDF extraction.
- `pdftoppm` from Poppler for optional page rendering.
- Platform OCR/PDF tools when a page has no usable text layer.
- No third-party Python package is required.
- No network access is required during execution.

The evaluation image declares its own runtime under `environment/resources.yaml`; use those pinned tools when available.

## Submission layout

```text
submission/
  SKILL.md
  README.md
  scripts/
    prepare_case.py
    check_bundle.py
    extract_document.py
    render_pages.py
    init_translation.py
    prepare_batches.py
    merge_batches.py
    translation_status.py
    check_translation.py
    assemble_deliverable.py
    build_evidence_report.py
    write_result.py
    check_delivery.py
    contract_utils.py
    finalize_case.py
    continuity_state.py
    smoke_test.py
    run_benchmark.py
  benchmarks/
    manifest.json
    terminology/
    evidence/
    relations/
  benchmark-evidence.json
  EVIDENCE.md
  GITHUB_URL.txt
  references/
    output-schema.md
    translation-quality.md
    rubric-evidence.md
    failure-handling.md
    continuity-recovery.md
    SCORING-CHECKLIST.md
  examples/
    illustrative-case.json
    illustrative-contract-results.json
    illustrative-glossary.json
    illustrative-result.json
    illustrative-task.md
    illustrative-translation.json
    mini-paper.txt
```

All files are text resources. The bundle uses no symlinks and no local author paths.

## Inputs

The evaluator supplies:

- `/input/case.json`: case ID, task metadata, and the case-specific `output_contract`;
- `/input/task.md`: exact task instruction;
- the paper or other evidence file under `/input`;
- optionally `/input/environment/resources.yaml`.

Do not assume a domain from the title. Read the actual supplied file and task.

## Complete invocation

### 1. Prepare

```bash
python3 /skills/weekly-skill/scripts/prepare_case.py \
  --case /input/case.json \
  --input-root /input \
  --task /input/task.md \
  --output-dir /app/output \
  --work-dir /app/work \
```

Inspect `/app/output/case-brief.md`, `preparation.json`, `source-audit.json`, `contract-fields.json`, and `source-blocks.json`. The audit lists pages with missing or sparse text; render only those pages unless the task also requires broader figure inspection.

Preparation also writes `job-state.json` and `resume-brief.md`. At the start of a resumed run, read the brief first and follow its single `next_action`; do not replay completed batches from chat history.

If the PDF has no usable text layer, write one numbered OCR text file per page under `/app/work/ocr-pages` and rerun preparation with `--ocr-dir /app/work/ocr-pages`. OCR text then uses the same page IDs, terminology enforcement, and delivery checks as ordinary extraction. Inspect every page left in `source-audit.json.visual_review_queue`.

If `source-audit.json.workspace_warnings` reports a source hash or unit-ID mismatch, the existing translation belongs to a different extraction. Do not continue editing it as if it matched the new source. Use `init_translation.py --force` only in a disposable or fresh workspace, or migrate reviewed work explicitly by stable unit IDs and recheck it against the new source.

### 2. Initialize

```bash
python3 /skills/weekly-skill/scripts/init_translation.py \
  --source-blocks /app/output/source-blocks.json \
  --output-dir /app/output
```

Bibliographic entries after References/Bibliography and pure equation units are retained verbatim with a concrete basis, so requests stay focused on language-bearing prose. Confirm relevant terminology in `glossary.json`; set `status` to `confirmed` and `target` to the chosen rendering.

For a selected-section task, map the requested pages or section headings to exact `p###-b###` IDs before filling translations. Include the requested heading and all body, caption, table-header, equation, and note units required by the range. Do not substitute the paper title or abstract. See [the illustrative call](examples/illustrative-task.md) for the full shape of the workflow.

Candidate terminology is only a review queue. When repeated technical terms exist, confirm each relevant source term with one fixed target or mark a clear false positive `rejected`. A candidate-only glossary is blocking and cannot yield `success`.

### 3. Batch long work

```bash
python3 /skills/weekly-skill/scripts/prepare_batches.py \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --output-dir /app/work/translation-batches
```

The batch size is budget-aware by default. `manifest.json -> budget_plan` reports the chosen batch size, the projected batch count, the projected model-request count, and whether that fits the 64-request platform budget. `within_budget: false` means the document cannot be finished at any safe batch size, so scope must be narrowed or a partial result delivered deliberately. `--max-units`/`--max-chars` remain available as an explicit override.

`batch-###.json` is read-only context and includes a per-unit `quality_focus`. Translate the complete batch first, then perform a second semantic pass over sentence boundaries, referents, negation and quantifier scope, logical relations, hedging, terminology, tables, caption panels, and protected evidence. Fill each unit's `id`, `translation`, `notes`, and `basis`, set `review.completed` to `true`, list the six required review checks, and merge every 2-3 completed responses in one call. Omit `status` for ordinary translated prose. The v2 merger rejects a completed response without the semantic review record.

Run `prepare_batches.py` once. It refuses to overwrite response templates that already contain work; use `--reset` only when intentionally discarding all batch progress.

### 4. Merge and check progress

```bash
python3 /skills/weekly-skill/scripts/merge_batches.py \
  --translation /app/output/translation.json \
  --batch-dir /app/work/translation-batches \
  --strict
```

```bash
python3 /skills/weekly-skill/scripts/translation_status.py \
  --translation /app/output/translation.json \
  --batch-dir /app/work/translation-batches \
  --output-dir /app/output
```

The progress command returns `1` until all required units are present with a final status and basis, then `0`. `translation-progress.json.next_action` identifies the next response template or finalization step.

`job-state.json` adds the cross-session view: source identity, completed and pending units, batch merge readiness, evidence fingerprints, invalidation flags, and one safe next action. A quality or delivery report is current only when its recorded fingerprint matches the files on disk.

### 5. Fill the case contract

Edit `contract-results.json`. Every required field must contain actual case content. Use `not reported by the supplied source` with a page/unit reference when a requested item is absent; do not invent a value.

### 6. Finalize

Run a safety checkpoint right after the first merge, so an interrupted run still ships a real, honestly-labelled result:

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json \
  --checkpoint
```

`--checkpoint` reports `checkpoint: true` in `finalize-report.json`, keeps going when a gate fails, and succeeds as long as a parseable `result.json` was written. The final run below overwrites those checkpoint artifacts.

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json
```

Optional actual baseline:

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json \
  --baseline-translation /app/work/baseline-translation.json \
  --baseline-label "base-agent"
```

The finalizer returns non-zero unless every gate passes. Read `finalize-report.json`, `translation-check.json`, and `delivery-check.json`.

## Outputs

| Output | Purpose |
|---|---|
| `translation.md` | Clean target-language translation |
| `bilingual.md` | Page/block-aligned source and target with basis |
| `source-audit.json` | Per-page text density, structure inventory, and visual-review queue |
| `translation.json` | Authoritative aligned unit records |
| `translation-units.json` | Normalized aligned artifacts |
| `glossary.json` | Controlled terminology |
| `glossary.md` | Human-reviewable terminology table |
| `evidence-map.json` | Target segment to source-unit map |
| `translation-progress.json` | Remaining-unit count, per-page completion, and next batch action |
| `job-state.json` | Persistent stop point, source drift, batch state, evidence freshness, and one next action |
| `resume-brief.md` | Human/agent recovery brief for a new session |
| `translation-check.json` | Blocking quality checks |
| `human-confirmation.md` | Warning-level semantic risks with source and target excerpts |
| `translation-evidence.json` | Measured coverage, terminology, and protected-token metrics |
| `translation-evidence.md` | Human-readable metric summary |
| `result.json` | Case ID, status, sources, uncertainties, artifacts, and all contract fields |
| `delivery-check.json` | Final package and contract validation |

## Status and contract rules

Allowed statuses: `success`, `partial`, `failed`.

Use `success` only when all required units are accounted for, every non-skipped unit has a basis, confirmed terms are consistent, protected evidence is preserved, contract fields are non-empty, and both quality reports pass.

Every required unit must contain non-empty target material. `preserved` keeps source notation, `non_translatable` retains non-language material, and `skip` is rejected for any extracted non-empty unit. A missing text layer is handled through page rendering and platform OCR, not by marking prose as skipped.

Every field from `case.json.output_contract` must also be present at the top level of `result.json`. The writer and checker reject missing fields, nulls, empty containers, `TODO`, `TBD`, and angle-bracket placeholders.

## Glossary format

```json
{
  "source": "large language model",
  "aliases": ["LLM"],
  "target": "大语言模型",
  "accepted_targets": ["大语言模型"],
  "status": "confirmed",
  "scope": "paper",
  "note": "Confirmed from the abstract and methods."
}
```

Candidates are advisory. Only confirmed terms are enforced. Add a different accepted target only when the source supports it.

## Evidence and baseline protocol

`build_evidence_report.py` measures actual files:

- required-unit accounting;
- non-empty translation coverage;
- basis coverage;
- confirmed glossary consistency;
- retention of numbers, units, math, citations, cross-references, and links.

When no baseline translation is supplied, the comparison status is `not_measured`. When no elapsed-time or request metadata is supplied, those fields remain `not_measured`. The Skill does not invent a benchmark score, speed-up, or improvement value.

For a fair comparison, use the same source, glossary, case instruction, model, context window, and budget for both conditions; preserve raw outputs and repeat when nondeterministic. See `references/rubric-evidence.md`.

## Failure handling

- Render and inspect pages when PDF text extraction is empty or garbled.
- Re-enter platform OCR using `--ocr-dir`, preserve page numbering, and inspect missing-page warnings before claiming full coverage.
- Preserve unreadable equations/tables as source evidence and mark uncertainty.
- Keep reference entries unchanged when parsing fails.
- Correct any table flattening, summary-like compression, added number, missing caption panel, or weakened logical relation identified in `human-confirmation.md`; if it remains unresolved, record it in `result.json.uncertainties`.
- Return `partial` with a precise page/unit reason rather than guessing.
- Save completed batches and merge-able work before the time or request budget ends.

If `job-state.json` reports source drift or stale evidence, repair that condition before continuing. Source drift requires rerunning preparation and migrating only reviewed units by stable ID. Stale quality or delivery evidence requires rerunning the named check.

See `references/failure-handling.md` for the full matrix.

## Testing

```bash
python3 scripts/smoke_test.py
python3 scripts/run_benchmark.py --root benchmarks --out benchmark-evidence.json
```

The smoke test checks:

- case and contract preparation;
- source extraction and stable unit IDs;
- glossary/workspace initialization;
- context-carrying batches;
- required same-batch semantic review before merge;
- end-to-end finalization;
- persistent state creation and cross-session next-action reporting;
- invalidation of old quality and delivery evidence after a translation edit;
- source-identity drift blocking reuse of stale translations;
- page-level extraction auditing;
- missing citation, changed or added number, summary substitution, table flattening, lost caption panel, missing basis, empty non-translatable units, source-preserving prose, and missing contract-field failures;
- candidate-only terminology rejection;
- source-preserving batch merge and semantic-review rejection;
- automatic verbatim preservation of reference entries and pure equations;
- OCR page text entering the same page-aware pipeline.

Validate the submission constraints separately:

```bash
python3 scripts/check_bundle.py --root .
```

The check rejects non-UTF-8 files, caches, symlinks, local author paths, credential-like values, more than 50 files, any file over 500 KB, and a total bundle over 2 MB.

## Illustrative example

The files under `examples/` are synthetic and marked illustrative. They test interfaces and are not formal-case answers or benchmark results.

`benchmarks/` contains a reproducible failure-mode regression suite for terminology, evidence retention, and relation/negation checks. Run `python3 scripts/run_benchmark.py --root benchmarks --out benchmark-evidence.json` and read `EVIDENCE.md`. These are local method checks, not hidden-case answers or claims about an official platform score.

Use [examples/illustrative-task.md](examples/illustrative-task.md) to see one input, the complete call sequence, and an explicitly labelled illustrative `result.json`. It is synthetic and must not be presented as an official case result.

## Limitations

- OCR quality depends on the platform's OCR and source image quality.

Continuity-inspired state may change after every meaningful step; its revision counter records that change. It is coordination metadata, not evidence of translation quality.
- Automatic checks prove structural coverage and flag measurable semantic risks, but they do not prove literary elegance or resolve every referent, scope, or OCR ambiguity.
- Table reconstruction from a text layer may require visual/manual review.
- A numerical efficiency claim requires actual recorded run metadata.
- A public GitHub bonus can only be claimed with a real public URL verified while signed out.

## Maintenance

- Keep the `SKILL.md` frontmatter name stable.

The persistent-state model is adapted from Continuity v3.9.4 (MIT), without copying its workspace manager or runtime into the submission. See `references/continuity-recovery.md`.
- Update `metadata.version` when the workflow or output schema changes.
- Run `smoke_test.py` after script changes.
- Keep runtime outputs out of the Skill bundle.
- Never include credentials, private papers, participant data, local author paths, or unreviewed test answers.
- If adding `GITHUB_URL.txt`, verify the public repository and link directly to this submission directory.
