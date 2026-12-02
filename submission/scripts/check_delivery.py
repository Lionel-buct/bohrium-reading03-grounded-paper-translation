#!/usr/bin/env python3
"""Validate a completed translation package and its case-specific contract."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from contract_utils import validate_contract_fields
from continuity_state import translation_content_fingerprint


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_issue(
    issues: list[dict[str, Any]], severity: str, code: str, message: str
) -> None:
    issues.append({"severity": severity, "code": code, "message": message})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    result = read_json(output_dir / "result.json", {})
    case = read_json(Path(args.case_json), {})
    source = read_json(output_dir / "source-blocks.json", {})
    check = read_json(output_dir / "translation-check.json", {})
    evidence = read_json(output_dir / "evidence-map.json", {})
    units_document = read_json(output_dir / "translation-units.json", {})
    issues: list[dict[str, Any]] = []

    if not isinstance(result, dict) or not result:
        add_issue(issues, "error", "result_missing", "result.json is missing or invalid.")
        result = {}

    expected_case_id = case.get("case_id") or source.get("case_id")
    if expected_case_id and result.get("case_id") != expected_case_id:
        add_issue(
            issues,
            "error",
            "case_id_mismatch",
            f"result.json case_id must be {expected_case_id!r}.",
        )

    result_status = result.get("status")
    if result_status not in {"success", "partial", "failed"}:
        add_issue(
            issues,
            "error",
            "status_invalid",
            "result.json status must be success, partial, or failed.",
        )
    if result_status == "partial" and not str(result.get("status_reason", "")).strip():
        add_issue(
            issues,
            "error",
            "partial_reason_missing",
            "A partial result must explain its remaining limitation.",
        )

    artifacts = result.get("artifacts", {})
    if not isinstance(artifacts, dict):
        add_issue(issues, "error", "artifacts_invalid", "artifacts must be a JSON object.")
        artifacts = {}

    declared = 0
    for name, relative in artifacts.items():
        if relative is None:
            continue
        if not isinstance(relative, str):
            add_issue(
                issues,
                "error",
                "artifact_path_invalid",
                f"Artifact {name!r} must be a relative path string.",
            )
            continue
        declared += 1
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            add_issue(
                issues,
                "error",
                "artifact_path_escape",
                f"Artifact {name!r} must stay under /app/output.",
            )
            continue
        path = output_dir / relative_path
        if not path.exists() or not path.is_file() or path.stat().st_size == 0:
            add_issue(
                issues,
                "error",
                "artifact_missing",
                f"Artifact {name!r} is missing or empty: {relative}",
            )

    required_artifacts = {
        "translation_markdown",
        "bilingual_markdown",
        "aligned_units",
        "evidence_map",
        "source_blocks",
        "source_audit",
        "glossary",
        "quality_report",
        "measurement_report",
        "measurement_markdown",
        "glossary_markdown",
        "human_confirmation",
        "continuity_state",
        "resume_brief",
    }
    for name in required_artifacts:
        if not artifacts.get(name):
            add_issue(
                issues,
                "error",
                "required_artifact_undeclared",
                f"Required artifact {name!r} is not declared.",
            )

    coverage = float(check.get("coverage", 0.0) or 0.0)
    nonempty_coverage = float(check.get("nonempty_translation_coverage", 0.0) or 0.0)
    error_count = int(check.get("error_count", 0) or 0)
    unresolved = int(evidence.get("unresolved_segments", 0) or 0)
    protected = check.get("acceptance", {}).get("protected_tokens_preserved")
    basis_complete = check.get("acceptance", {}).get("basis_complete")
    glossary_consistent = check.get("acceptance", {}).get("glossary_consistent")
    translated_segments = int(evidence.get("translated_segments", 0) or 0)
    source_units = int(check.get("source_unit_count", 0) or 0)

    if result_status == "success":
        if check.get("status") != "success":
            add_issue(
                issues,
                "error",
                "status_overstated",
                "result.json claims success but translation-check is not successful.",
            )
        if coverage < 1.0:
            add_issue(issues, "error", "coverage_incomplete", "Coverage must reach 1.0.")
        if error_count:
            add_issue(
                issues,
                "error",
                "quality_errors_remain",
                "translation-check reports unresolved errors.",
            )
        if unresolved:
            add_issue(
                issues,
                "error",
                "unresolved_segments",
                "evidence-map reports unresolved translated segments.",
            )
        if protected is not True:
            add_issue(
                issues,
                "error",
                "protected_tokens_lost",
                "Translation check did not confirm protected-token preservation.",
            )
        if basis_complete is not True:
            add_issue(
                issues,
                "error",
                "basis_incomplete",
                "Translation check did not confirm a basis for every unit.",
            )
        if glossary_consistent is not True:
            add_issue(
                issues,
                "error",
                "glossary_inconsistent",
                "Translation check did not confirm terminology consistency.",
            )
        if source_units and translated_segments < source_units:
            add_issue(
                issues,
                "error",
                "evidence_incomplete",
                "Evidence map does not cover every required source unit.",
            )
        translation_path = output_dir / str(artifacts.get("translation_markdown", ""))
        if translation_path.is_file():
            text = translation_path.read_text(encoding="utf-8", errors="replace")
            if "[未完成翻译" in text:
                add_issue(
                    issues,
                    "error",
                    "placeholder_remains",
                    "The clean translation still contains an unresolved placeholder.",
                )

    translated_units = units_document.get("units", [])
    if isinstance(translated_units, list):
        for unit in translated_units:
            if not isinstance(unit, dict):
                continue
            status = str(unit.get("status", "pending")).lower()
            target_text = str(unit.get("translation", "")).strip()
            basis = str(unit.get("basis", "")).strip()
            if status not in {"skip"} and not basis:
                add_issue(
                    issues,
                    "error",
                    "aligned_unit_basis_missing",
                    f"Aligned unit {unit.get('id')!r} has no basis.",
                )
            if status in {"translated", "preserved"} and not target_text:
                add_issue(
                    issues,
                    "error",
                    "aligned_unit_empty",
                    f"Aligned unit {unit.get('id')!r} is marked {status!r} but is empty.",
                )
    else:
        add_issue(
            issues,
            "error",
            "aligned_units_invalid",
            "translation-units.json must contain a units array.",
        )

    source_path_value = source.get("source_path")
    if source_path_value:
        source_path = Path(str(source_path_value))
        if source_path.is_file() and source.get("source_sha256"):
            if sha256_file(source_path) != source.get("source_sha256"):
                add_issue(
                    issues,
                    "error",
                    "source_hash_mismatch",
                    "The source document changed after extraction.",
                )

    continuity = read_json(output_dir / "job-state.json", {})
    translation_document = read_json(output_dir / "translation.json", {})
    current_translation_hash = translation_content_fingerprint(translation_document)
    current_source_blocks_hash = (
        sha256_file(output_dir / "source-blocks.json")
        if (output_dir / "source-blocks.json").is_file()
        else None
    )
    if not isinstance(continuity, dict) or not continuity:
        add_issue(
            issues,
            "error",
            "continuity_state_missing",
            "job-state.json is missing or invalid.",
        )
    else:
        if continuity.get("schema_version") != "translation-continuity/v1":
            add_issue(
                issues,
                "error",
                "continuity_schema_invalid",
                "job-state.json must use the translation-continuity/v1 schema.",
            )
        if expected_case_id and continuity.get("case_id") != expected_case_id:
            add_issue(
                issues,
                "error",
                "continuity_case_mismatch",
                "job-state.json case_id must match the case.",
            )
        if continuity.get("invalidation", {}).get("source_drift") is True:
            add_issue(
                issues,
                "error",
                "continuity_source_drift",
                "Continuity state reports source drift; existing translations must not be delivered as current.",
            )
        recorded_translation_hash = continuity.get("evidence", {}).get(
            "translation_content_sha256"
        )
        if recorded_translation_hash != current_translation_hash:
            add_issue(
                issues,
                "error",
                "continuity_translation_stale",
                "job-state.json does not describe the current translation.",
            )
        recorded_source_blocks_hash = continuity.get("evidence", {}).get(
            "source_blocks_sha256"
        )
        if recorded_source_blocks_hash != current_source_blocks_hash:
            add_issue(
                issues,
                "error",
                "continuity_source_blocks_stale",
                "job-state.json does not describe the current source extraction.",
            )
        if result_status == "success":
            if continuity.get("progress", {}).get("complete") is not True:
                add_issue(
                    issues,
                    "error",
                    "continuity_progress_overstated",
                    "result.json claims success while continuity state still has pending units.",
                )
            if continuity.get("evidence", {}).get("translation_check", {}).get(
                "valid_for_current_work"
            ) is not True:
                add_issue(
                    issues,
                    "error",
                    "continuity_quality_evidence_stale",
                    "result.json claims success with stale quality evidence.",
                )

    contract_validation = validate_contract_fields(case, result)
    for field in contract_validation["missing_fields"]:
        add_issue(
            issues,
            "error",
            "contract_field_missing",
            f"Output-contract field {field!r} is absent from the top level of result.json.",
        )
    for field in contract_validation["placeholder_fields"]:
        add_issue(
            issues,
            "error",
            "contract_field_placeholder",
            f"Output-contract field {field!r} is null, empty, or a placeholder.",
        )
    declared_contract_validation = result.get("contract_validation")
    if (
        contract_validation["status"] == "failed"
        and isinstance(declared_contract_validation, dict)
        and declared_contract_validation.get("status") == "success"
    ):
        add_issue(
            issues,
            "error",
            "contract_validation_overstated",
            "result.json reports a successful contract validation despite missing fields.",
        )

    final_error_count = sum(issue["severity"] == "error" for issue in issues)
    warning_count = sum(issue["severity"] == "warning" for issue in issues)
    report = {
        "schema_version": "delivery-check/v1",
        "case_id": expected_case_id,
        "status": "success" if final_error_count == 0 else "failed",
        "translation_content_sha256": current_translation_hash,
        "source_blocks_sha256": current_source_blocks_hash,
        "result_sha256": (
            sha256_file(output_dir / "result.json")
            if (output_dir / "result.json").is_file()
            else None
        ),
        "declared_artifacts": declared,
        "error_count": final_error_count,
        "warning_count": warning_count,
        "coverage": coverage,
        "nonempty_translation_coverage": nonempty_coverage,
        "contract_validation": contract_validation,
        "issues": issues,
    }
    target = output_dir / "delivery-check.json"
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if final_error_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
