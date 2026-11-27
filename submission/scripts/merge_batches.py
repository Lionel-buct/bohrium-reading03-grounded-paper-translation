#!/usr/bin/env python3
"""Merge completed translation batch files back into translation.json."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--batch-dir", default="/app/work/translation-batches")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    translation_path = Path(args.translation)
    translation = read_json(translation_path)
    units = translation.get("units", [])
    if not isinstance(units, list):
        raise SystemExit("translation.json units is not an array")
    by_id = {str(unit.get("id")): unit for unit in units if isinstance(unit, dict)}
    scope = translation.get("scope", {}) if isinstance(translation, dict) else {}
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        required_ids = {
            unit_id
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        }
    else:
        required_ids = set(by_id)
    valid_statuses = {"translated", "preserved", "non_translatable", "skip"}
    merged_ids: set[str] = set()

    batch_dir = Path(args.batch_dir)
    batch_paths = sorted(batch_dir.glob("batch-*.json"))
    if not batch_paths:
        raise SystemExit(f"no batch files found under {batch_dir}")

    merged = 0
    errors: list[str] = []
    for batch_path in batch_paths:
        try:
            batch = read_json(batch_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{batch_path.name}: cannot read batch: {exc}")
            continue
        for item in batch.get("units", []):
            if not isinstance(item, dict):
                continue
            unit_id = str(item.get("id") or "")
            target = by_id.get(unit_id)
            if target is None:
                errors.append(f"{batch_path.name}: unknown unit id {unit_id!r}")
                continue
            if normalize(item.get("source")) != normalize(target.get("source")):
                errors.append(f"{batch_path.name}: source drift for {unit_id}")
                continue
            if unit_id in merged_ids:
                errors.append(f"{batch_path.name}: duplicate merge for {unit_id}")
                continue
            status = str(item.get("status", "pending") or "pending").strip().lower()
            translation_text = str(item.get("translation", "") or "").strip()
            basis = str(item.get("basis", "") or "").strip()
            if status not in valid_statuses:
                errors.append(f"{batch_path.name}: invalid status {status!r} for {unit_id}")
                continue
            if status in {"translated", "preserved"} and not translation_text:
                errors.append(f"{batch_path.name}: empty {status} text for {unit_id}")
                continue
            if status == "non_translatable" and not translation_text:
                errors.append(
                    f"{batch_path.name}: non-translatable units must still record the retained source text for {unit_id}"
                )
                continue
            if status != "skip" and not basis:
                errors.append(f"{batch_path.name}: missing basis for {unit_id}")
                continue
            target["translation"] = str(item.get("translation", "") or "")
            target["status"] = str(item.get("status", "pending") or "pending")
            target["notes"] = str(item.get("notes", "") or "")
            target["basis"] = str(item.get("basis", "") or "")
            merged_ids.add(unit_id)
            merged += 1

    write_json(translation_path, translation)
    pending = [
        unit.get("id")
        for unit in units
        if isinstance(unit, dict)
        and str(unit.get("id")) in required_ids
        and not str(unit.get("translation", "")).strip()
        and str(unit.get("status", "pending")).lower() not in {"skip", "non_translatable"}
    ]
    report = {
        "schema_version": "translation-batch-merge/v1",
        "status": "failed" if errors or (args.strict and pending) else "success",
        "batch_count": len(batch_paths),
        "merged_units": merged,
        "pending_units": pending,
        "errors": errors,
        "translation": str(translation_path),
    }
    write_json(batch_dir / "merge-report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors and not (args.strict and pending) else 1


if __name__ == "__main__":
    raise SystemExit(main())
