# Translation quality and verification

This Skill separates mechanical evidence gates from human semantic review. A green automated report does not prove that every sentence is elegant. It does prove that the required units are represented and that protected scientific evidence has not disappeared.

## Error-level gates

The following conditions make `translation-check.json` fail:

- a required source unit is missing, duplicated, or unknown;
- a non-empty extracted unit is marked `skip` or has no target text, including `preserved` and `non_translatable` units;
- source text differs from `source-blocks.json`;
- a unit is still `pending` or `unresolved`;
- a non-skipped unit has no `basis`;
- a confirmed glossary target is absent from any unit containing its source term;
- a number, percentage, scientific unit, equation token, citation marker, URL/DOI, or cross-reference is lost;
- a figure/table/equation/section/appendix reference no longer points to the same identifier.
- a language-bearing prose unit contains no target-language text for a Chinese target.
- a glossary contains candidate terms but no confirmed term when repeated technical terminology is present.
- a selected-scope request substitutes a title, abstract, or unrelated units for the requested page/section range.
- a long body paragraph is shortened so heavily that it looks like a summary rather than a complete translation.

`source-audit.json` adds a visual-review queue for pages with no or sparse text. Those pages still require human or multimodal inspection and cannot be converted into full success by relabeling prose as `non_translatable`.

If `source-audit.json.workspace_warnings` reports a source hash or unit-ID mismatch, stop reusing the old translation. Regenerate only when safe, or migrate reviewed units by stable IDs and recheck them against the new source.

Also read `job-state.json`. `invalidation.source_drift: true` means the current source identity no longer matches the translation. `evidence.stale_evidence` names any quality or delivery report produced before the latest translation, source-block, or result change; rerun those checks before using them as acceptance.

## Warning-level review

Warnings require human review but do not by themselves prove mistranslation:

- the target contains very little target-language text for a long source unit;
- the source contains a negation cue but the target lacks a recognized Chinese negation marker;
- the target contains a number or extra occurrence absent from that source unit (`number_added`);
- the source has clearly more sentence boundaries than the target (`sentence_boundaries_collapsed`);
- the target is shorter than expected for a body paragraph but remains above the hard summary-substitution threshold;
- a table-like unit appears to have lost row structure or columns (`table_structure_changed`);
- a figure/table caption no longer contains a source-visible panel label such as `(A)` or `(B)`;
- a source negation, hedging, conditional, concessive, or causal cue has no recognized target cue.

`human-confirmation.md` lists each warning with its unit ID, source anchor, and source/target excerpts. Fix clear issues before release. If a warning is a false positive or an honest unresolved ambiguity, retain the evidence and record it in `result.json.uncertainties`.

Candidate-only terminology is different: if repeated technical terms exist and no term is confirmed, the report emits an error rather than a warning. Mark irrelevant candidates `rejected`; do not leave the glossary in a state that looks complete but enforces nothing.

For selected scope, review the source heading-to-unit map as well as the sentence translations. Verify that the selected IDs start at the requested heading or page boundary, continue in source order across pages, and include required captions, table headers, equations, notes, and reference rows. A title or abstract is not a substitute for a requested section.

Warnings should be resolved or recorded in `uncertainties`. `--strict` makes warnings fatal.

## Semantic review checklist

For every paragraph, compare the source and translation in `bilingual.md` and confirm:

1. The sentence or paragraph boundaries correspond.
2. References and pronouns point to the same entity.
3. Negation applies to the same proposition and scope.
4. Causal, concessive, conditional, and contrast relations are unchanged.
5. Hedging such as may, suggest, indicate, likely, and potential retains its strength.
6. Quantifiers such as all, most, only, at least, and except retain their scope.
7. Numbers, units, sample sizes, error terms, and statistical notation are unchanged.
8. Equations and symbols are not silently normalized into a different meaning.
9. Figure/table panels and identifiers still identify the correct object.
10. Technical terms follow `glossary.json`, including headings and captions.
11. A first-use abbreviation is introduced consistently.
12. Selected units match the requested section or page range, including captions, table headers, equations, and notes required by the task.
13. Any unreadable, conflicting, or absent evidence is explicitly marked.
14. The translation is complete prose or table content, not a shortened gist.
15. Added numbers have a source justification; no value is duplicated during formatting.

Record the reason in the unit `basis`. Example forms:

- `Confirmed deep learning -> 深度学习; preserved [14] and 91.2%.`
- `Figure 3B retained as 图3B; no panel-level claim added.`
- `Not translated: software identifier unchanged by source convention.`
- `OCR uncertain in the exponent; original glyph retained and flagged in notes.`

Do not use a generic phrase such as “translated accurately” as the only basis.

## Metrics

`build_evidence_report.py` computes objective metrics from actual files:

- `accounted_coverage`: required units represented or intentionally non-translatable.
- `nonempty_translation_coverage`: required units with non-empty target text.
- `basis_coverage`: non-skipped units with a concrete basis.
- `glossary_consistency_rate`: confirmed-term mentions whose unit uses an accepted target.
- `protected_tokens.rate`: retained number, unit, math, citation, cross-reference, and link occurrences divided by source occurrences.
- `unexpected_number_occurrences`: target numbers not explainable by the corresponding source unit.
- `sentence_retention_rate`: approximate target/source sentence-boundary ratio for prose and captions.
- `table_units_checked` and `caption_units_checked`: units eligible for structural risk review.

These are evidence metrics, not an invented benchmark score. Report a gain only when a same-source baseline translation is supplied. Use [rubric-evidence.md](rubric-evidence.md) for the fair comparison protocol.

## Completion decision

Use `success` only if:

- `translation-check.json.status == "success"`;
- `delivery-check.json.status == "success"`;
- `contract_validation.status` is `success` or `not_applicable`;
- no unresolved placeholder appears in a deliverable;
- any machine warning has been reviewed and recorded honestly.

Otherwise use `partial` or `failed` and explain the limitation in `status_reason`.
