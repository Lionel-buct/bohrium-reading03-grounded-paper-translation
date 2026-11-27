#!/usr/bin/env python3
"""Split pending translation units into reviewable, context-carrying batches."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from check_translation import (
    AUTHOR_YEAR_CITATION,
    BRACKET_CITATION,
    HEDGING_CUE,
    LATEX_REFERENCE,
    NEGATION_CUE,
    REFERENCE_ENTRY,
    RELATION_CUES,
    SUPERSCRIPT_CITATION,
    math_tokens,
    number_tokens,
    sentence_count,
    table_like,
    unit_tokens,
)


SEMANTIC_REVIEW_CHECKS = [
    "sentence_boundaries",
    "referents",
    "negation_scope",
    "logical_relations",
    "hedging_quantifiers",
    "terminology_and_protected_evidence",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def quality_focus(unit: dict[str, Any]) -> list[str]:
    text = str(unit.get("source", "") or "")
    kind = str(unit.get("kind", "body") or "body")
    flags: list[str] = []
    if REFERENCE_ENTRY.search(text):
        flags.append("reference_entry_preserve")
    if kind == "caption":
        flags.append("caption_id_and_panels")
    if table_like(text, kind):
        flags.append("table_rows_and_cells")
    if sentence_count(text) >= 2:
        flags.append("sentence_boundaries")
    if NEGATION_CUE.search(text):
        flags.append("negation_scope")
    if HEDGING_CUE.search(text):
        flags.append("hedging_strength")
    if any(pattern.search(text) for pattern, _ in RELATION_CUES.values()):
        flags.append("logical_relation_direction")
    protected = (
        BRACKET_CITATION.findall(text)
        or LATEX_REFERENCE.findall(text)
        or SUPERSCRIPT_CITATION.findall(text)
        or AUTHOR_YEAR_CITATION.findall(text)
        or math_tokens(text)
        or number_tokens(text)
        or unit_tokens(text)
    )
    if protected:
        flags.append("protected_evidence_exact")
    return flags


def completed_response_templates(output_dir: Path) -> list[str]:
    completed: list[str] = []
    for path in sorted(output_dir.glob("batch-*.response.json")):
        try:
            response = read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        for unit in response.get("units", []) if isinstance(response, dict) else []:
            if not isinstance(unit, dict):
                continue
            status = str(unit.get("status", "pending") or "pending").lower()
            if (
                str(unit.get("translation", "") or "").strip()
                or str(unit.get("basis", "") or "").strip()
                or status not in {"", "pending"}
            ):
                completed.append(str(path))
                break
    return completed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--glossary", default="/app/output/glossary.json")
    parser.add_argument("--output-dir", default="/app/work/translation-batches")
    parser.add_argument("--max-units", type=int, default=8)
    parser.add_argument("--max-chars", type=int, default=5000)
    parser.add_argument("--include-completed", action="store_true")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Replace batch work even when response templates already contain work.",
    )
    args = parser.parse_args()

    translation = read_json(Path(args.translation))
    units = translation.get("units", [])
    if not isinstance(units, list) or not units:
        raise SystemExit("translation.json contains no units")
    glossary_path = Path(args.glossary)
    glossary = read_json(glossary_path) if glossary_path.exists() else {"terms": []}
    confirmed_terms = [
        term
        for term in glossary.get("terms", [])
        if isinstance(term, dict)
        and str(term.get("target", "")).strip()
        and str(term.get("status", "confirmed")).lower() not in {"candidate", "rejected"}
    ]
    candidate_terms = [
        term
        for term in glossary.get("terms", [])[:40]
        if isinstance(term, dict)
        and str(term.get("source", "")).strip()
        and str(term.get("status", "candidate")).lower() in {"candidate", "unconfirmed"}
    ]
    unit_positions = {
        str(unit.get("id")): index
        for index, unit in enumerate(units)
        if isinstance(unit, dict) and unit.get("id")
    }
    scope = translation.get("scope", {}) if isinstance(translation, dict) else {}
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        required = {unit_id for unit_id in scope.get("required_unit_ids", []) if isinstance(unit_id, str)}
    else:
        required = {unit.get("id") for unit in units if isinstance(unit, dict)}

    pending = []
    for unit in units:
        if not isinstance(unit, dict) or unit.get("id") not in required:
            continue
        translation_text = str(unit.get("translation", "")).strip()
        status = str(unit.get("status", "pending")).strip().lower()
        finalized = translation_text and status not in {"pending", "unresolved"}
        if not args.include_completed and finalized:
            continue
        if not args.include_completed and status in {"skip", "non_translatable"}:
            continue
        pending.append(unit)

    output_dir = Path(args.output_dir)
    if output_dir.exists():
        completed = completed_response_templates(output_dir)
        if completed and not args.reset:
            raise SystemExit(
                "Existing response templates contain work: "
                + ", ".join(completed)
                + ". Merge them first; use --reset only to discard this work."
            )
        for old in output_dir.glob("batch-*.json"):
            old.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)

    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    for unit in pending:
        chars = len(str(unit.get("source", "")))
        if current and (
            len(current) >= max(1, args.max_units)
            or current_chars + chars > max(1, args.max_chars)
        ):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(unit)
        current_chars += chars
    if current:
        batches.append(current)

    total_pending_chars = sum(len(str(unit.get("source", ""))) for unit in pending)
    created: list[str] = []
    response_templates: list[str] = []
    for index, batch_units in enumerate(batches, start=1):
        batch_id = f"batch-{index:03d}"
        response_name = f"{batch_id}.response.json"
        first = batch_units[0].get("source_ref")
        last = batch_units[-1].get("source_ref")
        first_index = unit_positions.get(str(batch_units[0].get("id")), 0)
        last_index = unit_positions.get(str(batch_units[-1].get("id")), len(units) - 1)
        before_units = units[max(0, first_index - 3) : first_index]
        after_units = units[last_index + 1 : last_index + 4]
        payload = {
            "schema_version": "translation-batch/v1",
            "batch_id": batch_id,
            "response_template": response_name,
            "case_id": translation.get("case_id"),
            "target_language": translation.get("target_language", "zh-CN"),
            "range": {"first": first, "last": last},
            "context_before": [
                {
                    "id": unit.get("id"),
                    "source_ref": unit.get("source_ref"),
                    "source": unit.get("source"),
                    "translation": unit.get("translation", ""),
                }
                for unit in before_units
                if isinstance(unit, dict)
            ],
            "context_after": [
                {
                    "id": unit.get("id"),
                    "source_ref": unit.get("source_ref"),
                    "source": unit.get("source"),
                    "translation": unit.get("translation", ""),
                }
                for unit in after_units
                if isinstance(unit, dict)
            ],
            "instructions": [
                "This batch file is read-only source context. Do not rewrite it.",
                f"Write the completed units to {response_name}, using the supplied response template.",
                "For each unit, fill id, translation, and a concise concrete basis. status may be omitted for translated text.",
                "Translate every sentence and paragraph. Do not summarize, omit, merge away, or add claims.",
                "Preserve table row/column order and caption identifiers/panels; retain reference entries verbatim unless the task explicitly requires translating them.",
                "Use preserved or non_translatable only for justified notation and identifiers; still retain non-empty target text.",
                "Preserve citations, cross-references, equations, numbers, units, URLs, DOIs, identifiers, negation, hedging, and scope.",
                "Before writing the response, perform a second semantic review of the draft against the source for the six semantic_review_checks. Correct every issue you find, then record the completed review.",
                "Do not add claims that are absent from the source.",
                "Complete every unit in this response; do not return a sample, summary, or partial batch unless a concrete source defect prevents it.",
            ],
            "semantic_review_checks": SEMANTIC_REVIEW_CHECKS,
            "confirmed_glossary": confirmed_terms,
            "candidate_glossary": candidate_terms,
            "units": [
                {
                    "id": unit.get("id"),
                    "page": unit.get("page"),
                    "source_ref": unit.get("source_ref"),
                    "kind": unit.get("kind"),
                    "source": unit.get("source"),
                    "translation": unit.get("translation", ""),
                    "status": unit.get("status", "pending"),
                    "notes": unit.get("notes", ""),
                    "basis": unit.get("basis", ""),
                    "quality_focus": quality_focus(unit),
                }
                for unit in batch_units
            ],
        }
        target = output_dir / f"{batch_id}.json"
        write_json(target, payload)
        created.append(str(target))

        response_path = output_dir / response_name
        write_json(
            response_path,
            {
                "schema_version": "translation-batch-response/v2",
                "batch_id": batch_id,
                "case_id": translation.get("case_id"),
                "review": {
                    "completed": False,
                    "checks": [],
                    "findings": [],
                },
                "units": [
                    {
                        "id": unit.get("id"),
                        "translation": "",
                        "notes": "",
                        "basis": "",
                    }
                    for unit in batch_units
                ],
            },
        )
        response_templates.append(str(response_path))

    manifest = {
        "schema_version": "translation-batches/v2",
        "case_id": translation.get("case_id"),
        "status": "ready" if created else "complete",
        "pending_unit_count": len(pending),
        "total_pending_chars": total_pending_chars,
        "max_units_per_batch": max(1, args.max_units),
        "max_source_chars_per_batch": max(1, args.max_chars),
        "batch_count": len(created),
        "batches": created,
        "response_templates": response_templates,
        "next_action": (
            f"Complete {response_templates[0]} and merge it before creating the next response."
            if response_templates
            else "All scoped units already contain translations; run translation_status.py."
        ),
    }
    write_json(output_dir / "manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
