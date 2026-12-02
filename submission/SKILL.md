---
name: grounded-paper-translation
description: Translate and analyze scientific papers with page-level provenance, enforced terminology, bilingual alignment, long-document batching, same-batch semantic review, and preservation checks for citations, equations, numbers, units, tables, caption panels, and cross-references. Use for full-paper or selected-section translation, bilingual readers, terminology-controlled translation, translation QA, and source-grounded scientific reading. 文献翻译、双语对照、术语表、长文分段续译、引用与公式核验、科研论文阅读与译后检查。
metadata:
  version: "3.4.0"
---

# Grounded Paper Translation

Use this Skill when a task asks for scientific translation, bilingual reading, terminology control, translation review, or source-grounded answers derived from a paper. The deliverable must remain traceable to the supplied source. Never invent missing text, references, values, terminology, benchmark scores, elapsed time, or interpretations.

## Operating contract

At runtime:

- Inputs are `/input/case.json`, `/input/task.md`, and the supplied scientific files.
- The installed Skill is under `/skills/weekly-skill`.
- Temporary work belongs under `/app/work`.
- Final artifacts and `result.json` belong under `/app/output`.
- Keep the original `case_id`.
- Put every case-specific `output_contract` field at the top level of `result.json`.
- A full success is allowed only when quality, contract, artifact, and evidence checks pass.
- Maintain `/app/output/job-state.json` and `/app/output/resume-brief.md`; they are the authoritative stop point, not chat history.
- Use only evidence from the supplied files. Do not use an earlier case as a prepared answer.

The platform budget is 64 model requests, 900 seconds, and 16384 tokens per response. Process the source incrementally: save valid partial work early, batch long documents, and reserve requests for terminology review and final validation.

Execution discipline:

1. Spend at most 10% of the budget on inspection and setup.
2. Treat the `prepare_batches.py` manifest as the execution plan. Its `budget_plan` block states the batch size, the projected batch count, and the projected request count for this specific document; do not invent a smaller batch size when the plan already fits.
3. Read one batch, translate all of its units, run the required second semantic pass in the same response, and write its response file. When two response files comfortably fit inside the 16384-token response limit, write both in one response. Never split a single batch across two responses.
4. Merge in groups: run `merge_batches.py` once after every 2-3 completed responses, then run `translation_status.py`. Merging every batch separately, and re-reading files that were already merged, are the largest avoidable request sinks.
5. If a paper is too large to finish, translate in this order: title, abstract, headings, captions, equations, tables, conclusions, then body pages in source order.
6. Use one targeted terminology pass over the 8-15 highest-impact repeated terms; do not spend requests re-reviewing every extracted candidate.
7. Run `finalize_case.py --checkpoint` once after the first merge so a valid partial `result.json` exists even if the run is cut short.
8. Reserve the last requests for the final `finalize_case.py` and contract repair. Never spend them on optional rendering, prose polishing, or a baseline rerun.
9. Do not run the authoring-only `smoke_test.py` or `check_bundle.py` during a scored case.

Continuity rule: after every state-changing step, read `job-state.json.next_action` and `resume-brief.md`. If `invalidation.source_drift` is true or `evidence.stale_evidence` is non-empty, repair that condition before continuing.

## Scoring-first delivery

Optimize the public 100-point rubric in this order:

- **Actual effect (40):** produce a complete sentence/paragraph-level translation, not a summary; preserve scientific evidence; and provide a page/block anchor and concrete `basis` for each unit.
- **Use gain (25):** make terminology enforcement, cross-page continuity, and protected-token checks executable rather than descriptive. If a same-source baseline is available, pass it to the finalizer; otherwise report `not_measured` and use the packaged benchmark as method evidence, never as an invented score.
- **Innovation gain (15):** demonstrate the stable-ID, terminology-lock, context-carrying batch, and protected-token gates with the scripts and benchmark.
- **Reliability (10):** use the provided OCR/render fallback, explicit source-drift detection, partial status, and page-level uncertainty records.
- **Ecosystem (10):** keep `README.md`, schemas, examples, benchmark, maintenance notes, and a verified public GitHub link complete.

Treat the platform-provided fixed cases and baseline as the only source of official performance claims. Never convert the local benchmark, platform score, or elapsed time into a fabricated claim.

## Required workflow

### 1. Inspect the case and contract

Read the actual files:

- `/input/case.json`
- `/input/task.md`
- `/input/environment/resources.yaml` or `/app/environment/resources.yaml`, if present
- the supplied paper, including figures, tables, equations, captions, notes, references, and appendices

Determine the requested language pair, full-versus-selected scope, document type, and every field under `case.json -> output_contract`. Do not infer paper content from its title or a domain label.

### 2. Prepare the source and contract scaffold

```bash
python3 /skills/weekly-skill/scripts/prepare_case.py \
  --case /input/case.json \
  --input-root /input \
  --task /input/task.md \
  --output-dir /app/output \
  --work-dir /app/work \
```

This extracts the primary document into stable page-aware units and writes:

- `/app/output/source-blocks.json`
- `/app/output/preparation.json`
- `/app/output/case-brief.md`
- `/app/output/source-audit.json`
- `/app/output/contract-fields.json`
- `/app/output/contract-results.json`
- `/app/output/draft-result.template.json`
- `/app/output/job-state.json`
- `/app/output/resume-brief.md`

Read `case-brief.md`, `contract-fields.json`, and `preparation.json` before translating. If several documents exist and the primary paper is ambiguous, rerun with `--source /input/<paper>` after inspecting the task.

Read `resume-brief.md` at the start of a resumed session. It names the exact stop point, risks, evidence freshness, and one next action.

Read `source-audit.json` next. If it lists `visual_review_queue` pages, render those pages before claiming full coverage. Do not render every page by default; visual review is needed for sparse text, scanned pages, tables, figures, and equations.

If extraction fails or contains little text, render the relevant pages and inspect them:

```bash
python3 /skills/weekly-skill/scripts/render_pages.py \
  --source-blocks /app/output/source-blocks.json \
  --output-dir /app/output \
  --page 1,3-5
```

If the PDF has no usable text layer, use the platform OCR tool, preserve the OCR method and uncertain glyphs in `notes`, and avoid inventing missing cells or formulas.

Save one OCR text file per page, such as `/app/work/ocr-pages/page-001.txt`, then rerun preparation so OCR text enters the same stable-unit and contract pipeline:

```bash
python3 /skills/weekly-skill/scripts/prepare_case.py \
  --case /input/case.json \
  --input-root /input \
  --task /input/task.md \
  --output-dir /app/output \
  --work-dir /app/work \
  --ocr-dir /app/work/ocr-pages
```

OCR page filenames must contain their page number. Missing pages remain in `source-audit.json` as visual-review gaps; inspect them before claiming full coverage.

Use the platform PDF/OCR tools when needed. OCR is evidence with uncertainty, not ground truth to repair silently.

If `source-audit.json.workspace_warnings` reports that an existing `translation.json` has a different source hash or unit IDs, do not reuse that translation. Rerun `init_translation.py --force` only when the existing work is known to be disposable or has been migrated by stable IDs and reviewed against the new source. Keep old reviewed work in a separate workspace when migration is uncertain.

### 3. Initialize translation and terminology

```bash
python3 /skills/weekly-skill/scripts/init_translation.py \
  --source-blocks /app/output/source-blocks.json \
  --output-dir /app/output
```

This creates `/app/output/translation.json` and `/app/output/glossary.json`. Bibliographic entries after a References/Bibliography heading and pure equation units are retained verbatim with a concrete basis so requests stay focused on language-bearing prose. Confirm the relevant terms in `glossary.json` by setting `status` to `confirmed` and giving one fixed `target`. Candidates remain advisory; confirmed terms are enforced.

Initialization refreshes `job-state.json`. Its source fingerprint binds the translation to the extracted units; do not continue if `invalidation.source_drift` becomes true.

If the source contains repeated technical terms, a glossary made only of `candidate` entries is a blocking error, not a completed terminology step. Confirm each relevant term with a source-grounded target; mark clear false positives `rejected`. Candidate-only terminology cannot produce `success`.

For a selected-section task, edit `translation.json -> scope`:

```json
{
  "mode": "selected",
  "required_unit_ids": ["p004-b002", "p004-b003"]
}
```

Map the task's page, section, subsection, table, or figure range to exact `p###-b###` IDs before translating. Use the source headings, page text, and `source-blocks.json` ordering; include the requested heading and every body, caption, table header, equation, note, or reference row belonging to that range that the contract requires. A section that crosses pages must retain every matching unit in source order. If a boundary is ambiguous, record the ambiguity in `notes` or `uncertainties` and include the smallest defensible complete range.

Do not substitute the paper title, abstract, or a generic summary for an explicitly requested section. Do not select only body paragraphs when the requested section also contains captions, table headers, equations, or notes required by the contract.

### 4. Translate in context-carrying batches

For more than one response-sized unit set, prepare batches:

```bash
python3 /skills/weekly-skill/scripts/prepare_batches.py \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --output-dir /app/work/translation-batches
```

Do not pass a fixed `--max-units` unless you have measured that the default is wrong for this document. The default is budget-aware: it sizes each batch to the largest value that still fits the 16384-token response limit, which minimises the number of batches and therefore the requests and wall-clock time. Read `manifest.json -> budget_plan` before translating:

```json
{
  "reason": "largest_safe_batch",
  "request_budget": 64,
  "batch_budget": 21,
  "total_pending_units": 400,
  "max_units_per_batch": 24,
  "projected_batches": 17,
  "projected_requests": 52.8,
  "within_budget": true,
  "advice": "..."
}
```

`within_budget: false` means the planned work cannot fit the request budget even at the largest safe batch size. In that case do not start a translation you cannot finish: narrow the scope to the pages or sections the task actually requests, or translate the priority units listed in the execution discipline and deliver an honest partial result with the remaining gap recorded.

Pass `--max-units`/`--max-chars` only to reproduce a measured, better plan; the manifest then reports `reason: "explicit_limits"` and the same projections.

Each `batch-###.json` is read-only source context and carries surrounding source context, a per-unit `quality_focus`, and the confirmed glossary. Do not rewrite it or repeat its source fields. Translate the complete batch first, then perform a second semantic pass against the source. Write the corrected compact result to the matching `batch-###.response.json` template:

Prepare batches once. After a response contains work, rerunning `prepare_batches.py` stops with an error to protect it; use `--reset` only when you intentionally discard all existing response work.

```json
{
  "schema_version": "translation-batch-response/v2",
  "batch_id": "batch-001",
  "case_id": "original-case-id",
  "review": {
    "completed": true,
    "checks": [
      "sentence_boundaries",
      "referents",
      "negation_scope",
      "logical_relations",
      "hedging_quantifiers",
      "terminology_and_protected_evidence"
    ],
    "findings": []
  },
  "units": [
    {
      "id": "p004-b003",
      "translation": "target-language rendering",
      "notes": "ambiguity or reviewer action, if any",
      "basis": "brief evidence-based explanation of terminology, relation, and protected tokens"
    }
  ]
}
```

The second pass must compare every source sentence with its draft, fix omissions or summary-like compression, check pronouns, negation and quantifier scope, causal/concessive/conditional direction, hedging strength, terminology, tables, caption panels, and protected evidence, and only then set `review.completed` to `true`. Record any honestly unresolved item in `review.findings`; do not use the review record as a substitute for correcting clear errors.

Omit `status` for ordinary translated prose; the merger defaults it to `translated`. Add `preserved` or `non_translatable` only when justified, and still provide non-empty target material. `basis` is required for every non-skipped unit. It must explain the concrete translation decision, not merely say "accurate translation." Mention relevant terminology, negation or scope, tables/caption panels, and protected citations/equations/numbers when present. A v2 response without the completed semantic review is rejected by the merger.

Merge every 2-3 completed responses with a single call. The merger applies all completed `batch-*.response.json` files at once, so merging after each batch separately only burns requests:

```bash
python3 /skills/weekly-skill/scripts/merge_batches.py \
  --translation /app/output/translation.json \
  --batch-dir /app/work/translation-batches \
  --strict
```

With `--strict` the merger exits `1` while any required unit is still pending. That is the normal state until the last batch is merged: read `merge-report.json` and confirm `errors` is empty, and do not treat the non-zero exit as a failure.

Check the remaining count and the next response file after every merge:

```bash
python3 /skills/weekly-skill/scripts/translation_status.py \
  --translation /app/output/translation.json \
  --batch-dir /app/work/translation-batches \
  --output-dir /app/output
```

The command returns `1` while work remains and `0` only when every required unit has target text, a final status, and a basis. Read `/app/output/translation-progress.json`; complete `next_action` before starting another response.

Read `translation-progress.json.next_action` for batch mechanics and `job-state.json.next_action` for the single safe cross-session step. If quality or delivery evidence is listed as stale, rerun the corresponding check instead of citing the old pass.

Use these statuses:

- `translated`: translated and reviewed.
- `preserved`: intentionally retained, such as a pure identifier or unchanged reference entry.
- `non_translatable`: not language-bearing; retain the source notation in `translation` and explain it in `basis`.
- `skip`: only for an empty extraction artifact; extracted non-empty units cannot be skipped.
- `pending` / `unresolved`: incomplete; these prevent `success`.

Every required unit, including `preserved` and `non_translatable`, must contain non-empty target material. A `skip` or an empty unit can never count toward full success.

Translation rules:

- Translate complete sentences and paragraphs; never replace a unit with a summary, paraphrase, or one-sentence gist.
- Keep source paragraph and sentence boundaries visible. Joining clauses is acceptable only when no proposition, qualification, or logical relation is lost.
- Preserve meaning, logical relation, negation, hedging, qualifiers, and scope.
- Preserve `[12]`, `\cite{key}`, author-year citations, and every citation marker.
- Preserve equations, mathematical notation, numbers, units, percentages, sample sizes, and uncertainty.
- Preserve `Figure 2`, `Table 3`, `Eq. (1)`, `Section 2.1`, and appendix/supplementary identifiers, adapting the label to Chinese when appropriate.
- Keep gene/protein names, formulas, software names, dataset IDs, and abbreviations when the source treats them as names.
- Translate captions while retaining panel letters and figure/table identifiers. Keep source-visible `(A)`, `(B)`, ranges, and combined panel labels.
- For tables, preserve row and column order, headers, cell values, units, and empty/uncertain cells. Do not flatten a table into an explanatory paragraph.
- Keep bibliographic reference entries verbatim by default so author order, year, journal, volume, pages, and DOI cannot drift. Translate them only when the task explicitly asks for it.
- Keep one confirmed target rendering for each term across headings, body, captions, and conclusions.
- Record source contradictions and unreadable symbols instead of smoothing them away.

### 5. Fill every output-contract field

Edit `/app/output/contract-results.json` from the case-specific scaffold. Each required field must be present, non-null, non-empty, and free of `TODO`, `TBD`, or angle-bracket placeholders. The final result writer merges these fields into the top level of `result.json`.

If the source does not report a requested value, state `not reported by the supplied source` with the searched page or unit. Do not replace missing evidence with a guess.

### 6. Build evidence and deliver

Right after the first merge, write a safety checkpoint so the case never ends with no result at all:

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json \
  --checkpoint
```

`--checkpoint` keeps going when a quality gate fails and succeeds as long as a parseable `result.json` was written, so the shipped status is an honest `partial` rather than a missing deliverable. Rerun the finalizer without `--checkpoint` at the end; the final run overwrites the checkpoint artifacts.

Run the complete finalizer:

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json
```

For a fair baseline comparison, pass an actual baseline translation created from the same source and glossary:

```bash
python3 /skills/weekly-skill/scripts/finalize_case.py \
  --case-json /input/case.json \
  --output-dir /app/output \
  --contract-results /app/output/contract-results.json \
  --baseline-translation /app/work/baseline-translation.json \
  --baseline-label "base-agent-run-1"
```

The finalizer runs:

1. `check_translation.py`
2. `assemble_deliverable.py`
3. `build_evidence_report.py`
4. `write_result.py`
5. `check_delivery.py`
6. continuity-state refresh inside the finalizer

Expected outputs include:

- `translation.md`: clean target text.
- `bilingual.md`: source/translation alignment with page references and basis.
- `source-audit.json`: page-level text density and visual-review queue.
- `translation.json` and `translation-units.json`: aligned unit records.
- `glossary.json` and `glossary.md`: controlled terminology.
- `evidence-map.json`: target segment to source-unit mapping.
- `translation-progress.json`: remaining units, per-page completion, and next batch action.
- `translation-check.json`: hard quality gates.
- `job-state.json`: source identity, progress, batch state, evidence freshness, invalidation flags, and one next action.
- `resume-brief.md`: concise cross-session handoff with stop point, files to read, risks, and acceptance.
- `human-confirmation.md`: actionable warning list with source/target excerpts for semantic risks.
- `translation-evidence.json` and `.md`: measured quality metrics and optional baseline delta.
- `result.json`: status, sources, uncertainties, contract fields, and artifact paths.
- `delivery-check.json`: final package validation.

Read the reports. Do not call a result successful if `translation-check.json`, `delivery-check.json`, or the contract validation fails.

## Quality gates

A successful package has:

- all required units accounted for and no unresolved placeholders;
- no non-empty source unit marked `skip`, and every required unit has non-empty target material;
- exact source text and stable source-unit IDs preserved;
- selected scope mapped to exact source units, with the requested range rather than a title or abstract substituted;
- no unreviewed source-hash or unit-ID workspace warning;
- a non-empty `basis` for every non-skipped unit;
- page-level references for every translated segment;
- confirmed terminology applied consistently to every source unit containing that term;
- repeated technical terminology confirmed or explicitly rejected, never left candidate-only;
- mathematical expressions, citations, cross-references, URLs/DOIs, numbers, and units preserved;
- no unexplained added number, summary-like long paragraph, collapsed sentence inventory, flattened table, or missing caption panel;
- every semantic warning either corrected or recorded in `human-confirmation.md` and `result.json.uncertainties`;
- a non-empty value for every required case-specific contract field;
- clean and bilingual deliverables plus a glossary and evidence map;
- measured evidence without invented benchmark values;
- no source drift, stale quality/delivery fingerprints, or pending units in `job-state.json`;
- `result.json -> status` equal to `success` only after every gate passes.

The quality checker treats missing numbers, units, citations, math, and cross-references as errors. Added numbers, sentence-count collapse, summary-like compression, table flattening, weak negation/hedging/relation cues, and missing caption panels are review warnings. Fix them before release unless the bilingual source/target review justifies retaining them; record the residual item honestly.

## Failure handling

- If extraction has no text, render pages and use OCR. Mark uncertain glyphs and affected cells.
- If extraction has no usable text layer, write one numbered OCR text file per page and rerun `prepare_case.py --ocr-dir /app/work/ocr-pages`; inspect every missing-page warning.
- If a table cannot be reconstructed, preserve its source reference and clearly identify cells requiring human confirmation.
- If `table_structure_changed` appears, restore row/column order and cell values instead of explaining the table in prose.
- If `number_added`, `sentence_boundaries_collapsed`, `translation_may_be_summary`, or `caption_panel_missing` appears, compare the exact source and target excerpts in `human-confirmation.md` and revise the unit.
- If a formula is an image or unreadable, keep the original reference/glyph and mark an uncertainty; never guess.
- If a reference entry cannot be parsed, preserve the original reference and mark it `preserved`.
- If a source is incomplete, contradictory, mixed-language, or lacks a requested item, return `partial` with page/unit-level reasons.
- If the target language is unspecified, follow the case contract, then `task.md`, then `target_language` in the source metadata.
- If baseline or timing is unavailable, report `not_measured`; never fabricate a comparison.
- If `job-state.json` reports `stale_source`, rerun preparation and migrate only reviewed units by stable ID; never silently reuse the old translation.
- If `stale_evidence` is non-empty, rerun the named quality or delivery check before using its result.
- After an interruption, resume from `resume-brief.md.next_action` rather than repeating completed batches.

## Reference files

Run `python3 /skills/weekly-skill/scripts/check_bundle.py --root /skills/weekly-skill` only when authoring or auditing the bundle. It validates UTF-8 text files, the 50-file limit, 500 KB per-file limit, 2 MB total limit, and symlink/cache restrictions.

- [translation-quality.md](references/translation-quality.md): review checklist and metric definitions.
- [output-schema.md](references/output-schema.md): aligned unit, glossary, result, and contract formats.
- [rubric-evidence.md](references/rubric-evidence.md): scoring-dimension mapping and fair comparison protocol.
- [failure-handling.md](references/failure-handling.md): degradation and escalation matrix.
- [continuity-recovery.md](references/continuity-recovery.md): state schema, source-drift invalidation, stale-evidence rules, and safe resume protocol.
- [SCORING-CHECKLIST.md](references/SCORING-CHECKLIST.md): point-by-point delivery checklist aligned to the public rubric.
- [benchmark-evidence.json](benchmark-evidence.json), [EVIDENCE.md](EVIDENCE.md), and `benchmarks/`: reproducible regression evidence, not official scores.
- [GITHUB_URL.txt](GITHUB_URL.txt): verified public repository and submission path, when published.
