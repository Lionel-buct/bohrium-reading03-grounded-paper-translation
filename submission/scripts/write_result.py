#!/usr/bin/env python3
"""Assemble result.json from translation artifacts, checks, and case contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from contract_utils import find_contract, validate_contract_fields


CORE_FIELDS = {
    "case_id",
    "status",
    "summary",
    "target_language",
    "artifacts",
    "sources",
    "change_records",
    "uncertainties",
    "verification",
    "contract_validation",
    "output_contract",
}


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--summary", required=True)
    parser.add_argument("--contract-results", default=None)
    parser.add_argument("--sources", default=None)
    parser.add_argument("--changes", default=None)
    parser.add_argument("--uncertainties", default=None)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    case = read_json(Path(args.case_json), {})
    source = read_json(output_dir / "source-blocks.json", {})
    check = read_json(output_dir / "translation-check.json", {})
    evidence = read_json(output_dir / "evidence-map.json", {})
    glossary = read_json(output_dir / "glossary.json", {})
    translation_document = read_json(output_dir / "translation.json", {})

    contract_results = (
        read_json(Path(args.contract_results), {}) if args.contract_results else {}
    )
    user_sources = read_json(Path(args.sources), []) if args.sources else []
    changes = read_json(Path(args.changes), []) if args.changes else []
    uncertainties = (
        read_json(Path(args.uncertainties), []) if args.uncertainties else []
    )
    if not isinstance(contract_results, dict):
        raise ValueError("--contract-results must point to a JSON object")
    if not isinstance(user_sources, list):
        raise ValueError("--sources must point to a JSON array")
    if not isinstance(changes, list):
        raise ValueError("--changes must point to a JSON array")
    if not isinstance(uncertainties, list):
        raise ValueError("--uncertainties must point to a JSON array")

    clean_path = output_dir / "translation.md"
    bilingual_path = output_dir / "bilingual.md"
    units_path = output_dir / "translation-units.json"
    evidence_path = output_dir / "evidence-map.json"
    source_path = output_dir / "source-blocks.json"
    source_audit_path = output_dir / "source-audit.json"
    glossary_path = output_dir / "glossary.json"
    quality_path = output_dir / "translation-check.json"
    evidence_report_path = output_dir / "translation-evidence.json"
    evidence_markdown_path = output_dir / "translation-evidence.md"
    glossary_markdown_path = output_dir / "glossary.md"
    human_confirmation_path = output_dir / "human-confirmation.md"
    unresolved = int(evidence.get("unresolved_segments", 0) or 0)
    coverage = float(check.get("coverage", 0.0) or 0.0)
    basis_coverage = float(check.get("metrics", {}).get("basis_coverage", 0.0) or 0.0)
    glossary_rate = float(
        check.get("metrics", {}).get("glossary_consistency_rate", 0.0) or 0.0
    )
    check_ok = check.get("status") == "success"
    files_ok = all(
        path.exists() and path.stat().st_size > 0
        for path in (
            clean_path,
            bilingual_path,
            units_path,
            evidence_path,
            source_path,
            source_audit_path,
            quality_path,
            evidence_report_path,
            evidence_markdown_path,
            human_confirmation_path,
        )
    )
    source_ok = source.get("status") != "failed" and bool(source.get("units"))

    derived_sources = []
    for segment in evidence.get("segments", []):
        if not isinstance(segment, dict):
            continue
        derived_sources.append(
            {
                "source_ref": segment.get("source_ref"),
                "page": segment.get("page"),
                "target_segment": segment.get("segment_id"),
                "evidence": segment.get("unit_id"),
            }
        )
    sources = user_sources or derived_sources

    if not uncertainties:
        for issue in check.get("issues", []):
            if not isinstance(issue, dict) or issue.get("severity") != "warning":
                continue
            uncertainties.append(
                {
                    "unit_id": issue.get("unit_id"),
                    "code": issue.get("code"),
                    "message": issue.get("message"),
                    "status": "requires_human_confirmation",
                }
            )
        for unit in translation_document.get("units", []):
            if not isinstance(unit, dict) or not str(unit.get("notes", "")).strip():
                continue
            uncertainties.append(
                {
                    "unit_id": unit.get("id"),
                    "source_ref": unit.get("source_ref"),
                    "message": str(unit.get("notes", "")).strip(),
                    "status": "recorded_during_translation",
                }
            )

    verification = {
        "coverage": coverage,
        "translated_units": check.get("translated_unit_count"),
        "nonempty_translation_units": check.get("nonempty_translation_unit_count"),
        "source_units": check.get("source_unit_count"),
        "unresolved_segments": unresolved,
        "error_count": check.get("error_count"),
        "warning_count": check.get("warning_count"),
        "semantic_warnings_require_review": check.get("acceptance", {}).get(
            "semantic_warnings_require_review", check.get("warning_count")
        ),
        "basis_coverage": basis_coverage,
        "protected_tokens_preserved": check.get("acceptance", {}).get(
            "protected_tokens_preserved"
        ),
        "glossary_consistency_rate": glossary_rate,
        "glossary_terms_confirmed": sum(
            1
            for term in glossary.get("terms", [])
            if isinstance(term, dict)
            and str(term.get("target", "")).strip()
            and str(term.get("status", "confirmed")).lower()
            not in {"candidate", "rejected", "unconfirmed"}
        ),
        "source_sha256": source.get("source_sha256"),
        "extraction_method": source.get("extraction_method"),
    }

    result = {
        "case_id": case.get("case_id") or source.get("case_id"),
        "status": "partial",
        "summary": args.summary,
        "target_language": source.get("target_language", "zh-CN"),
        "artifacts": {
            "translation_markdown": "translation.md" if clean_path.exists() else None,
            "bilingual_markdown": "bilingual.md" if bilingual_path.exists() else None,
            "aligned_units": "translation-units.json" if units_path.exists() else None,
            "evidence_map": "evidence-map.json" if evidence_path.exists() else None,
            "source_blocks": "source-blocks.json" if source_path.exists() else None,
            "source_audit": "source-audit.json" if source_audit_path.exists() else None,
            "glossary": "glossary.json" if glossary_path.exists() else None,
            "quality_report": "translation-check.json" if quality_path.exists() else None,
            "measurement_report": "translation-evidence.json" if evidence_report_path.exists() else None,
            "measurement_markdown": "translation-evidence.md" if evidence_markdown_path.exists() else None,
            "glossary_markdown": "glossary.md" if glossary_markdown_path.exists() else None,
            "human_confirmation": (
                "human-confirmation.md" if human_confirmation_path.exists() else None
            ),
            "continuity_state": (
                "job-state.json" if (output_dir / "job-state.json").is_file() else None
            ),
            "resume_brief": (
                "resume-brief.md" if (output_dir / "resume-brief.md").is_file() else None
            ),
        },
        "sources": sources,
        "change_records": changes,
        "uncertainties": uncertainties,
        "verification": verification,
        "output_contract": find_contract(case),
        "contract_validation": {},
    }

    for field, value in contract_results.items():
        if field not in CORE_FIELDS:
            result[field] = value

    contract_validation = validate_contract_fields(case, result)
    result["contract_validation"] = contract_validation
    defects: list[str] = []
    if not source_ok:
        defects.append("source extraction is missing or failed")
    if not check_ok:
        defects.append("translation quality check did not pass")
    if coverage < 1.0:
        defects.append("required translation units are not fully accounted for")
    if basis_coverage < 1.0:
        defects.append("one or more translations lack a recorded basis")
    if glossary_rate < 1.0:
        defects.append("confirmed terminology is not consistently applied")
    if unresolved:
        defects.append("evidence map contains unresolved segments")
    if not files_ok:
        defects.append("one or more required artifacts are missing or empty")
    if contract_validation["status"] == "failed":
        defects.append("one or more output-contract fields are missing or placeholders")

    success = not defects
    result["status"] = "success" if success else "partial"
    result["status_reason"] = (
        "All required units and contract fields were accounted for, and all quality checks passed."
        if success
        else "; ".join(defects)
    )

    target = output_dir / "result.json"
    target.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(target)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
