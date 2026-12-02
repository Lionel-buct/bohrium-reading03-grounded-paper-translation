# Scoring checklist

This checklist maps the public 100-point rubric to concrete artifacts. It is an authoring and review checklist, not a claim that any score has been awarded.

## Actual effect - 40 points

- [ ] Task completion: every required unit has a non-empty target and an honest status.
- [ ] Correctness: terminology follows the confirmed glossary; negation, hedging, scope, references, equations, numbers, units, and citations match the source.
- [ ] Completeness: complete sentences and paragraphs, headings, captions, table headers and cells, equation units, conclusions, and requested contract fields are covered; no paragraph is replaced by a summary.
- [ ] Verifiability: every segment has a page/block anchor and a concrete `basis`; unresolved items identify page and unit ID.
- [ ] Semantic review: each v2 batch records sentence, referent, negation, relation, hedging, terminology, and protected-evidence checks before merge.
- [ ] Warning review: `human-confirmation.md` issues are corrected or recorded in `result.json.uncertainties`.

Evidence: `translation.json`, `bilingual.md`, `evidence-map.json`, `translation-progress.json`, `translation-check.json`, `translation-evidence.json`.

## Use gain - 25 points

- [ ] Quality gain: protected-token retention and terminology consistency are measured on the supplied task.
- [ ] Efficiency gain: batching and stable IDs remove manual reordering; report time/request savings only when run metadata exists.
- [ ] Gain verifiability: use a same-source baseline when available; otherwise report `not_measured` and point to the authored regression benchmark as method evidence.

Evidence: `translation-evidence.json`, `benchmark-evidence.json`, `EVIDENCE.md`.

## Innovation gain - 15 points

- [ ] New capability: stable page/block IDs, confirmed terminology lock, same-batch semantic review, source-drift rejection, and protected scientific tokens are executable checks.
- [ ] Resumability: `job-state.json` preserves progress and one next action; stale evidence is invalidated after edits.
- [ ] Method improvement: context-carrying batches preserve cross-page and cross-column continuity.
- [ ] Innovation evidence: benchmark cases demonstrate terminology drift, evidence loss, and relation/negation failures; smoke tests additionally cover summary substitution, added numbers, table flattening, and lost caption panels.

Evidence: `scripts/`, `translation-check.json`, `benchmark-evidence.json`.

## Reliability - 10 points

- [ ] Invocation and usability: valid frontmatter, complete runbook, and explicit input/output paths.
- [ ] Stability: source hashes, duplicate-unit rejection, pending-state rejection, batch merge checks, and repeatable smoke tests.
- [ ] Recovery: `resume-brief.md` identifies the exact stop point, source drift, stale evidence, and next acceptance after interruption.
- [ ] Exception handling: OCR fallback, page rendering, source drift, unreadable notation, partial delivery, and manual-review records.

Evidence: `SKILL.md`, `README.md`, `scripts/prepare_case.py`, `scripts/merge_batches.py`, `references/failure-handling.md`.

## Ecosystem contribution - 10 points

- [ ] Documentation: usage, dependencies, schemas, status rules, limitations, and maintenance are complete.
- [ ] Reusability: scripts, glossary schema, batch flow, field dictionary, and regression fixtures work without domain-specific private files.
- [ ] Sharing value: `GITHUB_URL.txt` points directly to an anonymously accessible public repository path.

Evidence: entire bundle, `benchmarks/`, `GITHUB_URL.txt`.

## GitHub bonus - up to 5 points

- [ ] The repository is public and accessible while signed out.
- [ ] `GITHUB_URL.txt` contains the direct repository/path URL and an optional relative file line.
- [ ] No credentials, private papers, local author paths, or unreviewed formal answers are included.

Evidence: `GITHUB_URL.txt`, public repository check.
