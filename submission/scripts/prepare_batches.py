#!/usr/bin/env python3
"""Split pending translation units into reviewable, context-carrying batches."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--glossary", default="/app/output/glossary.json")
    parser.add_argument("--output-dir", default="/app/work/translation-batches")
    parser.add_argument("--max-units", type=int, default=12)
    parser.add_argument("--max-chars", type=int, default=7000)
    parser.add_argument("--include-completed", action="store_true")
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
        if not args.include_completed and str(unit.get("translation", "")).strip():
            continue
        if not args.include_completed and str(unit.get("status", "pending")).lower() in {
            "skip",
            "non_translatable",
        }:
            continue
        pending.append(unit)

    output_dir = Path(args.output_dir)
    if output_dir.exists():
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

    created: list[str] = []
    for index, batch_units in enumerate(batches, start=1):
        batch_id = f"batch-{index:03d}"
        first = batch_units[0].get("source_ref")
        last = batch_units[-1].get("source_ref")
        first_index = unit_positions.get(str(batch_units[0].get("id")), 0)
        last_index = unit_positions.get(str(batch_units[-1].get("id")), len(units) - 1)
        before_units = units[max(0, first_index - 3) : first_index]
        after_units = units[last_index + 1 : last_index + 4]
        payload = {
            "schema_version": "translation-batch/v1",
            "batch_id": batch_id,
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
                "Translate every unit below from its exact source text.",
                "Fill translation, status, notes, and basis for every unit.",
                "Preserve citations, cross-references, equations, numbers, units, URLs, DOIs, identifiers, negation, hedging, and scope.",
                "Do not add claims that are absent from the source.",
                "Use status translated for completed text, preserved for intentionally unchanged notation, non_translatable for identifiers, and pending only if not completed.",
            ],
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
                }
                for unit in batch_units
            ],
        }
        target = output_dir / f"{batch_id}.json"
        write_json(target, payload)
        created.append(str(target))

    manifest = {
        "schema_version": "translation-batches/v1",
        "case_id": translation.get("case_id"),
        "pending_unit_count": len(pending),
        "batch_count": len(created),
        "batches": created,
    }
    write_json(output_dir / "manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if created else 1


if __name__ == "__main__":
    raise SystemExit(main())
