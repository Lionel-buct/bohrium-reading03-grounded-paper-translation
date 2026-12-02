# Failure handling and escalation

The Skill must degrade honestly. A partial, traceable result is better than a complete-looking fabrication.

## Failure matrix

| Condition | Detection | Action | Required record |
|---|---|---|---|
| `pdftotext` missing or fails | extraction process error | Use platform PDF text tool, render pages, inspect visually | `translation-preparation` error and affected pages |
| Scanned page or no text layer | empty/sparse page output | Render page, run OCR, compare layout | page, OCR method, uncertain glyphs |
| OCR page text is available | numbered `/app/work/ocr-pages/page-*.txt` files | Rerun `prepare_case.py --ocr-dir /app/work/ocr-pages`; keep page numbers stable | OCR directory, extraction method, missing pages |
| Sparse page in `source-audit.json` | low per-page character count | Render the listed page and inspect tables/figures before claiming success | page ID and visual-review note |
| Multi-column reading order error | blocks interleave unrelated text | Inspect bbox and page image; split/reorder units explicitly | original block IDs and ordering change |
| Table is an image or garbled | missing cells/columns | Preserve table reference; describe only visible cells; flag unknown cells | page/table number and unresolved cells |
| Equation image or symbol unclear | math token missing/uncertain | Retain original image/glyph or LaTeX; mark uncertainty | page/equation number and original evidence |
| Citation appears lost | `citation_not_preserved` | Restore exact marker or explain source defect | unit ID and restored marker |
| Number/unit mismatch | `number_not_preserved` / `unit_not_preserved` | Recheck source and translation; correct or flag OCR error | unit ID and both values |
| Added number | `number_added` | Remove the unexplained occurrence or document the source-grounded formatting reason | unit ID and extra value |
| Summary-like compression | `summary_substitution_risk` / `translation_may_be_summary` | Translate the missing sentences; do not shorten a paragraph into a gist | unit ID and source/target length evidence |
| Collapsed sentence inventory | `sentence_boundaries_collapsed` | Compare each source sentence and restore omitted propositions or visible boundaries | unit ID and sentence counts |
| Table flattened to prose | `table_structure_changed` | Rebuild row/column order, headers, cells, values, and units; flag unreadable cells | unit ID and table number |
| Caption panel lost | `caption_panel_missing` | Restore the exact panel label and identifier | unit ID and source panel |
| Cross-reference mismatch | `cross_reference_not_preserved` | Restore identifier and target label | unit ID and source anchor |
| Confirmed term absent | `glossary_term_missing` | Apply confirmed target or revise glossary only with evidence | term, unit, decision |
| Source changes after extraction | `source-audit.json.workspace_warnings` hash or unit-ID mismatch | Rerun extraction; use `--force` only in a fresh/disposable workspace, or migrate reviewed units by stable ID | old/new hash and migration decision |
| Continuity state reports source drift | `job-state.json.invalidation.source_drift` | Stop reuse of the old translation; rerun preparation and migrate only reviewed units by stable ID | old/new source hash, unit-ID match, migration decision |
| Quality evidence changed after validation | `job-state.json.evidence.stale_evidence` includes `translation-check` | Rerun `check_translation.py` or the finalizer before citing the report | current translation fingerprint and report fingerprint |
| Delivery evidence changed after validation | `job-state.json.evidence.stale_evidence` includes `delivery-check` | Rerun `finalize_case.py`; do not deliver against an old result hash | current result hash and delivery fingerprint |
| Batch source drift | exact source comparison | Reject merge for that unit; regenerate batch | batch file and unit ID |
| Missing semantic review | v2 batch response has no completed review record | Re-read the source and corrected draft, complete all six checks, and set `review.completed` to true | batch ID and review record |
| Prose marked non-translatable | target-language and content checks | Translate the prose, or retain and flag only genuinely non-language notation | unit ID and retained source notation |
| Empty contract field | contract placeholder check | Fill from source evidence or mark not reported | field, search scope |
| Missing renderer | render process failure | Keep editable artifact; use platform renderer | renderer error and artifact path |
| Time/request budget likely exceeded | pending batches remain | Save partial deliverables; prioritize required scope | remaining units and next action |
| Cross-repetition instability | differing output quality | Record repetition ID and variance; do not cherry-pick as representative | baseline and repeat logs |

## Status rules

- `success`: complete, validated, no unresolved placeholders.
- `partial`: some requested units, pages, fields, or artifacts remain unresolved, but the delivered work is usable and traceable.
- `failed`: source cannot be read or the required output cannot be produced.
- `refused`: only when the request violates a safety or access constraint; scientific uncertainty alone is `partial`, not refusal.

Do not use `success` merely because a fluent translation was generated. Do not use `failed` merely because one optional term needs review.

## Manual takeover points

Escalate to a human reviewer when:

- OCR cannot distinguish a sign, exponent, subscript, unit, or gene name;
- the source contains contradictory values that change the conclusion;
- a table's row/column alignment is ambiguous;
- a case-specific contract field cannot be derived from the supplied source;
- licensing or privacy prevents redistribution of the paper;
- a public baseline comparison cannot use the same source and budget.

Record the exact page, block, unit ID, and requested decision so another user can resume without rereading the whole paper.

## Safe partial delivery

When time or requests run out:

1. Preserve `source-blocks.json`, glossary, and all completed unit translations.
2. Preserve `job-state.json` and `resume-brief.md` so the next session knows the exact stop point.
3. Merge only source-drift-free batches.
4. Run `finalize_case.py` so the package records gaps honestly.
5. Keep `result.json.status` as `partial`.
6. State the remaining pages/units and the next concrete action in `status_reason`.
