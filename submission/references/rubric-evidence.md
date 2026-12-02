# Rubric evidence and fair comparison

This file maps the public scoring dimensions to executable evidence. It does not claim a score and does not substitute for the platform's fixed cases, baseline runs, or human review.

## Scoring-dimension map

| Public dimension | Implemented mechanism | Reviewable evidence |
|---|---|---|
| Actual completion | Actual source extraction; stable units; full/selected scope; compact response merge; remaining-unit reporting | `source-blocks.json`, `translation.json`, `translation-progress.json`, `evidence-map.json`, coverage metrics |
| Resumable completion | Persistent phase, revision, pending units, merge readiness, and one next action | `job-state.json`, `resume-brief.md` |
| Source coverage audit | Per-page text density and a visual-review queue for sparse pages | `source-audit.json`, rendered review pages |
| Correctness | Exact source preservation; confirmed terminology; protected-token checks; negation, hedging, and relation warnings; same-batch semantic review | `translation-check.json`, `bilingual.md`, per-unit `basis`, uncertainty records |
| Completeness | Full-sentence translation checks; summary-substitution detection; figure/table/caption/equation/citation/unit checks; all required units accounted for | Error-level issue codes, semantic warnings, and coverage |
| Verifiability | Page/block IDs, source hashes, bilingual alignment, basis per unit | `bilingual.md`, `evidence-map.json`, `result.json.sources` |
| Quality gain | Same-source optional baseline comparison | `translation-evidence.json.comparison.delta` |
| Efficiency gain | Small read-only batches, compact responses, immediate merges, and optional actual run metadata | `prepare_batches.py`, `translation_status.py`, `translation-evidence.json.run_metadata` |
| Gain verifiability | Hash-linked measured inputs; explicit `not_measured` state | Evidence report hashes and notes |
| New capability | Terminology enforcement, context-carrying batches, mandatory same-batch semantic review, protected scientific tokens, contract hard gates | `check_translation.py`, `prepare_batches.py`, `merge_batches.py`, `check_delivery.py` |
| Method improvement | Deterministic prepare/translate/merge/finalize pipeline | Scripts and README workflow |
| Innovation evidence | Metric deltas and failure detections for summary substitution, added numbers, table flattening, and lost caption panels | Evidence report and smoke-test negative cases |
| Invocation and usability | Valid frontmatter, trigger description, CLI entry points, field schemas | `SKILL.md`, `README.md`, examples |
| Stability | Hash checks, source drift checks, contract validation, repeatable smoke test | `merge_batches.py`, `check_delivery.py`, `smoke_test.py` |
| Stale-evidence control | Source, translation, source-block, and result fingerprints invalidate old quality/delivery reports | `translation-check.json.content_fingerprints`, `delivery-check.json`, `job-state.json` |
| Exception handling | OCR/render fallback through `--ocr-dir`, missing-page audit, partial status, uncertainty and change records | `failure-handling.md`, `source-audit.json`, result fields |
| Documentation | Setup, dependencies, inputs, outputs, statuses, limits, maintenance | `README.md`, reference files |
| Reusability | Generic PDF/DOCX/text support; no domain labels required; glossary reuse | scripts, schemas, illustrative example |
| Sharing value | Portable text-only Skill and tested workflow | bundle manifest, public repository link if supplied separately |
| Bundle compliance | Enforced text-only, file-count, size, encoding, cache, symlink, local-path, and credential checks | `check_bundle.py` output |

## Fair baseline protocol

The platform controls the official fixed cases and comparison. Any claim in a public repository or report must remain separate from those hidden formal runs.

For a local fair comparison:

1. Use the same source file, case instruction, target language, glossary, model, context window, and request budget for both conditions.
2. Run a base condition without the Skill.
3. Run the Skill condition with the same case and glossary.
4. Repeat each condition at least three times where nondeterminism exists.
5. Preserve raw outputs, not only summaries.
6. Use the same normalization rules for units and protected tokens.
7. Record actual elapsed time, model request count, manual intervention count, and failures. Do not estimate them after the fact.
8. Report missing measurements as `not_measured`.

Save the baseline as an aligned translation object with matching source-unit IDs. Then run:

```bash
python3 scripts/build_evidence_report.py \
  --source-blocks /app/output/source-blocks.json \
  --translation /app/output/translation.json \
  --glossary /app/output/glossary.json \
  --baseline-translation /app/work/baseline-translation.json \
  --baseline-label "base-agent" \
  --run-metadata /app/work/run-metadata.json \
  --output-dir /app/output
```

## Metrics and interpretation

The report measures:

- accounted coverage;
- non-empty translation coverage;
- basis coverage;
- glossary consistency rate;
- retention rate for numbers, units, math tokens, citations, cross-references, and links.

A higher rate is not automatically a better literary translation. It demonstrates that a measurable specification is satisfied. Semantic accuracy and readability still require human review against the source.

## Efficiency evidence

The workflow reduces repeated manual steps by:

- extracting page-aware units once;
- generating a reusable glossary workspace;
- carrying context across batches;
- merging by stable IDs;
- requiring one second semantic pass per batch without another model request;
- assembling bilingual and clean outputs automatically;
- validating evidence and contract fields before delivery.

Only a recorded run can support a numerical time or request-saving claim. The batch size may need to decrease for dense tables, equations, or low-token responses.

## Public sharing

If a public repository is available, place `GITHUB_URL.txt` at the submission root:

```text
https://github.com/<owner>/<repository>
submission
```

The second line is the optional relative directory. Verify the link in a signed-out browser and confirm the repository contains no secrets, private papers, local paths, or unreviewed participant data.
