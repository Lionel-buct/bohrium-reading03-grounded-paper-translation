#!/usr/bin/env python3
"""Report remaining translation units and identify the next batch response."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from continuity_state import write_state


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def required_unit_ids(translation: dict[str, Any]) -> list[str]:
    units = [unit for unit in translation.get("units", []) if isinstance(unit, dict)]
    ids = [str(unit.get("id")) for unit in units if unit.get("id")]
    scope = translation.get("scope", {})
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        declared = {
            str(unit_id)
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        }
        return [unit_id for unit_id in ids if unit_id in declared]
    return ids


def response_state(
    batch_dir: Path, translation_by_id: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    templates = sorted(batch_dir.glob("batch-*.response.json"))
    first_incomplete: str | None = None
    ready_to_merge: list[str] = []
    response_units = 0
    complete_units = 0
    complete_responses = 0
    for path in templates:
        response = read_json(path, {})
        units = response.get("units", []) if isinstance(response, dict) else []
        units = [unit for unit in units if isinstance(unit, dict)]
        if not units:
            continue
        response_units += len(units)
        complete_here = 0
        for unit in units:
            unit_id = str(unit.get("id") or "")
            status = str(unit.get("status", "translated") or "translated").lower()
            translation_text = str(unit.get("translation", "") or "").strip()
            basis = str(unit.get("basis", "") or "").strip()
            if (
                unit_id
                and translation_text
                and status in {"translated", "preserved", "non_translatable", "skip"}
                and (status == "skip" or basis)
            ):
                complete_here += 1
            elif first_incomplete is None:
                first_incomplete = str(path)
        complete_units += complete_here
        if complete_here < len(units):
            continue
        complete_responses += 1
        merged = True
        for unit in units:
            unit_id = str(unit.get("id") or "")
            target = translation_by_id.get(unit_id, {})
            if str(target.get("translation", "") or "").strip() != str(
                unit.get("translation", "") or ""
            ).strip():
                merged = False
                break
        if not merged:
            ready_to_merge.append(str(path))
    return {
        "response_batch_count": len(templates),
        "complete_response_batch_count": complete_responses,
        "response_unit_count": response_units,
        "complete_response_unit_count": complete_units,
        "first_incomplete_response": first_incomplete,
        "ready_to_merge_responses": ready_to_merge,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--batch-dir", default="/app/work/translation-batches")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    translation_path = Path(args.translation)
    translation = read_json(translation_path, {})
    if not isinstance(translation, dict) or not translation.get("units"):
        raise SystemExit("translation.json is missing or contains no units")

    required = required_unit_ids(translation)
    units = {
        str(unit.get("id")): unit
        for unit in translation.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    pending: list[str] = []
    blocking: list[str] = []
    missing_basis: list[str] = []
    pages: dict[str, dict[str, int]] = {}

    for unit_id in required:
        unit = units.get(unit_id, {})
        page = str(unit.get("page", "?"))
        page_row = pages.setdefault(page, {"required": 0, "complete": 0, "pending": 0})
        page_row["required"] += 1
        translation_text = str(unit.get("translation", "")).strip()
        basis = str(unit.get("basis", "")).strip()
        status = str(unit.get("status", "pending")).strip().lower()
        if not translation_text or status in {"pending", "unresolved"}:
            pending.append(unit_id)
            page_row["pending"] += 1
            continue
        page_row["complete"] += 1
        if status in {"translated", "preserved", "non_translatable"} and not basis:
            missing_basis.append(unit_id)
        if status not in {"translated", "preserved", "non_translatable"}:
            blocking.append(f"{unit_id}: non-final status {status!r}")

    response_templates = response_state(Path(args.batch_dir), units)
    total = len(required)
    complete = total - len(pending)
    is_complete = not pending and not missing_basis and not blocking
    if is_complete:
        next_action = (
            "All required units are complete; fill the output contract and run "
            "finalize_case.py."
        )
    elif response_templates["first_incomplete_response"]:
        next_action = (
            "Complete and merge "
            f"{response_templates['first_incomplete_response']}."
        )
    elif response_templates["ready_to_merge_responses"]:
        next_action = (
            "Merge the completed response template(s) "
            f"{', '.join(response_templates['ready_to_merge_responses'])}, "
            "then rerun translation_status.py."
        )
    else:
        next_action = (
            "Run prepare_batches.py, then complete the first response template."
        )
    report = {
        "schema_version": "translation-progress/v1",
        "case_id": translation.get("case_id"),
        "status": "complete" if is_complete else "incomplete",
        "required_units": total,
        "complete_units": complete,
        "pending_units": len(pending),
        "completion_rate": round(complete / total, 4) if total else 0.0,
        "missing_basis_count": len(missing_basis),
        "blocking_count": len(blocking),
        "by_page": dict(sorted(pages.items(), key=lambda item: int(item[0]) if item[0].isdigit() else 0)),
        "pending_unit_ids": pending,
        "missing_basis_unit_ids": missing_basis,
        "blocking": blocking,
        "response_templates": response_templates,
        "next_action": next_action,
    }
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "translation-progress.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_state(output_dir, Path(args.batch_dir))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
