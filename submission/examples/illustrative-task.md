# ILLUSTRATIVE TASK (SYNTHETIC)

> This is a synthetic interface example. It is not an official competition case, hidden-case answer, benchmark result, or claim about platform performance.

## Input

Use:

- case: `examples/illustrative-case.json`
- source: `examples/mini-paper.txt`
- target language: Simplified Chinese (`zh-CN`)
- scope: the entire synthetic source

Translate the source faithfully, preserve protected evidence, record one basis per unit, fill both case-contract fields, and return every required source reference. The source is fabricated solely to exercise the interface.

## Minimal complete call

Run from the Skill root:

```bash
python3 scripts/prepare_case.py \
  --case examples/illustrative-case.json \
  --input-root examples \
  --task examples/illustrative-task.md \
  --source mini-paper.txt \
  --output-dir /tmp/illustrative-translation/output \
  --work-dir /tmp/illustrative-translation/work

python3 scripts/init_translation.py \
  --source-blocks /tmp/illustrative-translation/output/source-blocks.json \
  --output-dir /tmp/illustrative-translation/output

python3 scripts/prepare_batches.py \
  --translation /tmp/illustrative-translation/output/translation.json \
  --glossary /tmp/illustrative-translation/output/glossary.json \
  --output-dir /tmp/illustrative-translation/work/translation-batches \
  --max-units 8 \
  --max-chars 5000
```

For this synthetic example, treat `batch-###.json` as read-only source context. Copy the corresponding reviewed `translation`, `notes`, and `basis` values from `illustrative-translation.json` into each `batch-###.response.json` template; omit `status` for translated prose. Merge after each response and check progress:

```bash
python3 scripts/merge_batches.py \
  --translation /tmp/illustrative-translation/output/translation.json \
  --batch-dir /tmp/illustrative-translation/work/translation-batches \
  --strict

python3 scripts/translation_status.py \
  --translation /tmp/illustrative-translation/output/translation.json \
  --batch-dir /tmp/illustrative-translation/work/translation-batches \
  --output-dir /tmp/illustrative-translation/output

python3 scripts/finalize_case.py \
  --case-json examples/illustrative-case.json \
  --output-dir /tmp/illustrative-translation/output \
  --contract-results examples/illustrative-contract-results.json
```

## Illustrative output

The final `result.json` has the shape below. The values are synthetic and abbreviated from `illustrative-result.json`; they are not results from an official case.

```json
{
  "case_id": "illustrative-translation-example",
  "status": "success",
  "status_reason": "Illustrative synthetic units and contract fields passed the local checks.",
  "summary": "Synthetic translation example with page-level units.",
  "target_language": "zh-CN",
  "translation_summary": "The illustrative paper excerpt was translated with page-level source units, protected citations and equations, and a confirmed LLM terminology decision.",
  "terminology_decisions": [
    {
      "source": "large language model",
      "target": "大语言模型",
      "abbreviation": "LLM",
      "source_ref": "p.1 block 2"
    }
  ],
  "sources": [
    {
      "source_ref": "p.1 block 2",
      "page": 1,
      "target_segment": "t0002"
    }
  ],
  "uncertainties": [],
  "artifacts": {
    "translation_markdown": "translation.md",
    "bilingual_markdown": "bilingual.md",
    "aligned_units": "translation-units.json",
    "evidence_map": "evidence-map.json",
    "quality_report": "translation-check.json",
    "measurement_report": "translation-evidence.json"
  }
}
```

The complete synthetic object is in `illustrative-result.json`. It is explicitly marked illustrative and must not be uploaded or described as a formal test result.
