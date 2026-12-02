#!/usr/bin/env python3
"""Merge completed translation batch files back into translation.json."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from continuity_state import write_state


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


SEMANTIC_REVIEW_CHECKS = {
    "sentence_boundaries",
    "referents",
    "negation_scope",
    "logical_relations",
    "hedging_quantifiers",
    "terminology_and_protected_evidence",
}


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
    response_paths = sorted(batch_dir.glob("batch-*.response.json"))
    in_place_paths = [
        path
        for path in sorted(batch_dir.glob("batch-*.json"))
        if not path.name.endswith(".response.json")
    ]
    batch_paths = response_paths or in_place_paths
    if not batch_paths:
        raise SystemExit(f"no batch files found under {batch_dir}")

    merged = 0
    errors: list[str] = []
    semantic_reviews: dict[str, dict[str, Any]] = {}
    for batch_path in batch_paths:
        try:
            batch = read_json(batch_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{batch_path.name}: cannot read batch: {exc}")
            continue
        expected_batch_id = batch_path.name.removesuffix(".response.json")
        recorded_batch_id = str(batch.get("batch_id", "") or "").strip()
        if response_paths and recorded_batch_id and recorded_batch_id != expected_batch_id:
            errors.append(
                f"{batch_path.name}: batch_id {recorded_batch_id!r} does not match file name"
            )
            continue
        recorded_case_id = str(batch.get("case_id", "") or "").strip()
        expected_case_id = str(translation.get("case_id", "") or "").strip()
        if recorded_case_id and expected_case_id and recorded_case_id != expected_case_id:
            errors.append(
                f"{batch_path.name}: case_id {recorded_case_id!r} does not match translation"
            )
            continue
        review = batch.get("review")
        response_schema = str(batch.get("schema_version", "") or "")
        if response_paths and response_schema == "translation-batch-response/v2":
            if not isinstance(review, dict):
                errors.append(
                    f"{batch_path.name}: v2 response is missing the semantic review record"
                )
                continue
            completed = review.get("completed") is True
            checks = {
                str(value)
                for value in review.get("checks", [])
                if isinstance(value, str)
            }
            missing_checks = sorted(SEMANTIC_REVIEW_CHECKS - checks)
            findings = review.get("findings", [])
            if not completed:
                errors.append(
                    f"{batch_path.name}: semantic review is not marked completed"
                )
                continue
            if missing_checks:
                errors.append(
                    f"{batch_path.name}: semantic review is missing checks: "
                    + ", ".join(missing_checks)
                )
                continue
            if not isinstance(findings, list):
                errors.append(
                    f"{batch_path.name}: semantic review findings must be an array"
                )
                continue
            semantic_reviews[expected_batch_id] = review
        for item in batch.get("units", []):
            if not isinstance(item, dict):
                continue
            unit_id = str(item.get("id") or "")
            target = by_id.get(unit_id)
            if target is None:
                errors.append(f"{batch_path.name}: unknown unit id {unit_id!r}")
                continue
            if "source" in item and normalize(item.get("source")) != normalize(target.get("source")):
                errors.append(f"{batch_path.name}: source drift for {unit_id}")
                continue
            if unit_id in merged_ids:
                errors.append(f"{batch_path.name}: duplicate merge for {unit_id}")
                continue
            status = str(item.get("status", "pending") or "pending").strip().lower()
            translation_text = str(item.get("translation", "") or "").strip()
            basis = str(item.get("basis", "") or "").strip()
            if not str(item.get("status", "") or "").strip():
                status = "translated"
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
            target["status"] = status
            target["notes"] = str(item.get("notes", "") or "")
            target["basis"] = str(item.get("basis", "") or "")
            merged_ids.add(unit_id)
            merged += 1

    if semantic_reviews:
        prior_reviews = translation.get("semantic_reviews", {})
        if not isinstance(prior_reviews, dict):
            prior_reviews = {}
        prior_reviews.update(semantic_reviews)
        translation["semantic_reviews"] = prior_reviews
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
        "response_mode": "compact" if response_paths else "in_place",
        "batch_count": len(batch_paths),
        "merged_units": merged,
        "semantic_reviews_recorded": len(semantic_reviews),
        "pending_units": pending,
        "errors": errors,
        "translation": str(translation_path),
    }
    write_json(batch_dir / "merge-report.json", report)
    write_state(translation_path.parent, batch_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors and not (args.strict and pending) else 1


if __name__ == "__main__":
    raise SystemExit(main())
