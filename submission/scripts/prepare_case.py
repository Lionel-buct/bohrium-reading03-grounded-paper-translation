#!/usr/bin/env python3
"""Prepare a translation case, contract scaffold, and executable work plan."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from extract_document import (
    discover_source,
    read_json,
    sha256_file,
)
from continuity_state import write_state


CONTRACT_KEYS = {
    "output_contract",
    "outputcontract",
    "required_output_fields",
    "required_fields",
    "response_schema",
    "result_schema",
    "answer_schema",
    "output_schema",
}
CONTRACT_METADATA = {
    "$schema",
    "$id",
    "title",
    "description",
    "type",
    "version",
    "notes",
    "required",
    "properties",
    "additionalproperties",
    "fields",
}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def compact(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize_key(value: Any) -> str:
    return str(value or "").casefold().replace("-", "_").replace(" ", "_")


def find_contract(value: Any) -> Any:
    """Find the most likely case-specific output contract recursively."""
    if not isinstance(value, dict):
        return None
    queue: list[Any] = [value]
    while queue:
        current = queue.pop(0)
        if isinstance(current, dict):
            for key, child in current.items():
                if normalize_key(key) in CONTRACT_KEYS:
                    return child
                if isinstance(child, (dict, list)):
                    queue.append(child)
        elif isinstance(current, list):
            queue.extend(item for item in current if isinstance(item, (dict, list)))
    return None


def contract_required_fields(contract: Any) -> list[str]:
    if contract is None:
        return []
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, list):
        return [str(item) for item in contract if isinstance(item, str)]
    if not isinstance(contract, dict):
        return []
    required = contract.get("required")
    if isinstance(required, list):
        return [str(item) for item in required if isinstance(item, str)]
    properties = contract.get("properties")
    if isinstance(properties, dict):
        return [str(key) for key in properties]
    fields = contract.get("fields")
    if isinstance(fields, list):
        result: list[str] = []
        for field in fields:
            if isinstance(field, str):
                result.append(field)
            elif isinstance(field, dict):
                name = field.get("name") or field.get("field") or field.get("key")
                if name:
                    result.append(str(name))
        return result
    if isinstance(fields, dict):
        return [str(key) for key in fields]
    return [
        str(key)
        for key in contract
        if normalize_key(key) not in CONTRACT_METADATA and not str(key).startswith("_")
    ]


def contract_field_details(contract: Any, required_fields: list[str]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    properties = contract.get("properties") if isinstance(contract, dict) else None
    field_defs = contract.get("fields") if isinstance(contract, dict) else None
    required = set(contract.get("required", [])) if isinstance(contract, dict) and isinstance(contract.get("required"), list) else set()
    for name in required_fields:
        entry: dict[str, Any] = {"required": name in required or not required}
        definition = None
        if isinstance(properties, dict):
            definition = properties.get(name)
        if definition is None and isinstance(field_defs, dict):
            definition = field_defs.get(name)
        if isinstance(definition, dict):
            for key in ("type", "description", "enum", "default", "items"):
                if key in definition:
                    entry[key] = definition[key]
        details[name] = entry
    return details


def parse_json_blocks(text: str) -> list[Any]:
    parsed: list[Any] = []
    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE):
        try:
            parsed.append(json.loads(match.group(1).strip()))
        except json.JSONDecodeError:
            continue
    return parsed


def infer_case_id(case: dict[str, Any], fallback: str) -> str:
    for key in ("case_id", "caseId", "task_id", "taskId", "id"):
        value = case.get(key)
        if value not in (None, ""):
            return str(value)
    return fallback


def collect_materials(input_root: Path) -> list[dict[str, Any]]:
    materials: list[dict[str, Any]] = []
    for path in sorted(input_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.name.casefold() in {"case.json"}:
            continue
        try:
            relative = path.relative_to(input_root).as_posix()
        except ValueError:
            continue
        materials.append(
            {
                "path": str(path.resolve()),
                "relative_path": relative,
                "suffix": path.suffix.lower(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return materials


def run_script(script: Path, args: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        check=False,
    )


def build_source_audit(source_units: dict[str, Any]) -> dict[str, Any]:
    units = [unit for unit in source_units.get("units", []) if isinstance(unit, dict)]
    units_by_page: dict[int, list[dict[str, Any]]] = {}
    for unit in units:
        try:
            page = int(unit.get("page", 1) or 1)
        except (TypeError, ValueError):
            page = 1
        units_by_page.setdefault(page, []).append(unit)

    page_rows: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []
    source_type = str(source_units.get("source_type", "")).lower()
    for page in source_units.get("pages", []):
        if not isinstance(page, dict):
            continue
        page_number = int(page.get("page", 1) or 1)
        page_units = units_by_page.get(page_number, [])
        char_count = sum(len(str(unit.get("text", ""))) for unit in page_units)
        kinds: dict[str, int] = {}
        for unit in page_units:
            kind = str(unit.get("kind", "body"))
            kinds[kind] = kinds.get(kind, 0) + 1
        reasons: list[str] = []
        if char_count == 0:
            reasons.append("no_extractable_text")
        elif source_type == "pdf" and char_count < 80:
            reasons.append("sparse_text_layer")
        row = {
            "page": page_number,
            "char_count": char_count,
            "unit_count": len(page_units),
            "kinds": kinds,
            "requires_visual_review": bool(reasons),
            "reasons": reasons,
        }
        page_rows.append(row)
        if reasons:
            review_queue.append({"page": page_number, "reasons": reasons})

    inventory: dict[str, int] = {}
    for unit in units:
        kind = str(unit.get("kind", "body"))
        inventory[kind] = inventory.get(kind, 0) + 1
    warnings: list[str] = []
    if review_queue:
        pages = ", ".join(str(item["page"]) for item in review_queue)
        warnings.append(
            f"Render and inspect pages with sparse or missing text before claiming success: {pages}."
        )
    if source_units.get("alternatives"):
        warnings.append(
            "Multiple candidate source documents were found; confirm that the selected source matches task.md."
        )
    return {
        "schema_version": "translation-source-audit/v1",
        "case_id": source_units.get("case_id"),
        "source_type": source_type,
        "extraction_method": source_units.get("extraction_method"),
        "page_count": int(source_units.get("page_count", len(page_rows)) or 0),
        "unit_count": len(units),
        "total_char_count": sum(len(str(unit.get("text", ""))) for unit in units),
        "kind_inventory": inventory,
        "pages": page_rows,
        "visual_review_queue": review_queue,
        "warnings": warnings,
    }


def make_brief(
    case_id: str,
    task_text: str,
    contract: Any,
    required_fields: list[str],
    source: dict[str, Any],
    source_units: dict[str, Any],
    materials: list[dict[str, Any]],
    workspace_warnings: list[str] | None = None,
) -> str:
    audit = build_source_audit(source_units)
    workspace_warnings = workspace_warnings or []
    counts = audit["kind_inventory"]
    lines = [
        f"# Translation case brief: {case_id}",
        "",
        "## Input",
        "",
        f"- Primary source: `{source.get('path')}`",
        f"- Source type: `{source_units.get('source_type')}`",
        f"- Extraction method: `{source_units.get('extraction_method')}`",
        f"- Pages: {source_units.get('page_count')}",
        f"- Translation units: {source_units.get('unit_count')}",
        f"- Target language: `{source_units.get('target_language')}`",
        f"- Material files: {len(materials)}",
        "",
        "## Structure inventory",
        "",
    ]
    lines.extend(f"- `{kind}`: {count}" for kind, count in sorted(counts.items()))
    lines.extend(["", "## Extraction audit", ""])
    if audit["visual_review_queue"]:
        review_pages = ", ".join(
            str(item["page"]) for item in audit["visual_review_queue"]
        )
        lines.append(f"- Visual review required for pages: {review_pages}")
    else:
        lines.append("- No sparse or empty extracted pages were detected.")
    lines.extend(
        f"- {warning}"
        for warning in [*audit["warnings"], *workspace_warnings]
    )
    lines.extend(
        [
            "",
            "## Output contract",
            "",
            f"- Contract detected: `{contract is not None}`",
            f"- Required fields: {', '.join(f'`{field}`' for field in required_fields) or 'none declared'}",
            "",
            "Fill `/app/output/contract-results.json` with every required field. Do not leave a required field null or empty.",
            "",
            "## Task instructions",
            "",
            task_text.strip() or "No task.md was supplied.",
            "",
            "## Source units",
            "",
            "The authoritative units are in `/app/output/source-blocks.json`. Do not translate labels as a substitute for reading the source.",
            "",
            "## Required deliverables",
            "",
            "- `/app/output/translation.json`",
            "- `/app/output/glossary.json`",
            "- `/app/output/translation.md`",
            "- `/app/output/bilingual.md`",
            "- `/app/output/translation-units.json`",
            "- `/app/output/evidence-map.json`",
            "- `/app/output/result.json`",
            "- `/app/output/contract-results.json` when the case declares an output contract",
            "",
            "## Honest status",
            "",
            "Use `success` only when the requested scope is complete and all checks pass. Use `partial` when any source, page, table, equation, or contract field remains unresolved.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--source", default=None)
    parser.add_argument(
        "--ocr-dir",
        default=None,
        help="Directory of platform OCR page text files; forwarded to source extraction.",
    )
    parser.add_argument("--render-pages", action="store_true")
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()

    case_path = Path(args.case).resolve()
    input_root = Path(args.input_root).resolve()
    task_path = Path(args.task).resolve()
    output_dir = Path(args.output_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    case = read_json(case_path)
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    case_id = infer_case_id(case, case_path.parent.name or "translation-case")
    contract = find_contract(case)
    if contract is None:
        for block in parse_json_blocks(task_text):
            contract = find_contract(block)
            if contract is not None:
                break
    required_fields = contract_required_fields(contract)
    details = contract_field_details(contract, required_fields)

    script_dir = Path(__file__).resolve().parent
    extract_script = script_dir / "extract_document.py"
    render_script = script_dir / "render_pages.py"

    source_blocks_path = output_dir / "source-blocks.json"
    extract_args = [
        "--input-dir",
        str(input_root),
        "--output-dir",
        str(output_dir),
        "--case-json",
        str(case_path),
    ]
    if args.source:
        extract_args.extend(["--source", args.source])
    if args.ocr_dir:
        extract_args.extend(["--ocr-dir", args.ocr_dir])
    extracted = run_script(extract_script, extract_args)
    source_units = read_json(source_blocks_path)
    if extracted.returncode != 0 or source_units.get("status") == "failed":
        preparation = {
            "schema_version": "translation-preparation/v1",
            "case_id": case_id,
            "status": "failed",
            "error": source_units.get("error") or extracted.stdout or extracted.stderr,
            "case_path": str(case_path),
            "task_path": str(task_path) if task_path.exists() else None,
            "output_contract": contract,
            "required_contract_fields": required_fields,
        }
        write_json(output_dir / "preparation.json", preparation)
        print(json.dumps(preparation, ensure_ascii=False, indent=2))
        return 1

    pages = source_units.get("pages", [])
    source_audit = build_source_audit(source_units)
    workspace_warnings: list[str] = []
    existing_translation = read_json(output_dir / "translation.json")
    existing_units = existing_translation.get("units", [])
    if isinstance(existing_units, list) and existing_units:
        existing_ids = [
            str(unit.get("id"))
            for unit in existing_units
            if isinstance(unit, dict) and unit.get("id")
        ]
        new_ids = [
            str(unit.get("id"))
            for unit in source_units.get("units", [])
            if isinstance(unit, dict) and unit.get("id")
        ]
        if (
            existing_translation.get("source_sha256")
            != source_units.get("source_sha256")
            or existing_ids != new_ids
        ):
            workspace_warnings.append(
                "Existing translation.json does not match the new source hash or unit IDs. "
                "Rerun init_translation.py with --force before translating, or migrate reviewed units explicitly."
            )
    if workspace_warnings:
        source_audit["workspace_warnings"] = workspace_warnings
    write_json(output_dir / "source-audit.json", source_audit)
    write_json(work_dir / "source-audit.json", source_audit)
    if args.render_pages and source_units.get("source_type") == "pdf":
        run_script(
            render_script,
            [
                "--source-blocks",
                str(source_blocks_path),
                "--output-dir",
                str(output_dir),
                "--all",
                "--dpi",
                str(max(72, min(args.dpi, 300))),
            ],
            timeout=300,
        )

    source_path = source_units.get("source_path")
    source_name = Path(str(source_path)).name if source_path else "unknown"
    source = {
        "path": source_path,
        "name": source_name,
        "sha256": source_units.get("source_sha256"),
        "source_type": source_units.get("source_type"),
        "page_count": source_units.get("page_count"),
        "unit_count": source_units.get("unit_count"),
        "extraction_method": source_units.get("extraction_method"),
        "notes": source_units.get("notes", []),
    }
    materials = collect_materials(input_root)

    contract_template = {field: None for field in required_fields}
    write_json(output_dir / "contract-results.json", contract_template)
    write_json(
        output_dir / "contract-fields.json",
        {
            "schema_version": "translation-contract/v1",
            "case_id": case_id,
            "contract": contract,
            "required_fields": required_fields,
            "field_details": details,
            "filled": False,
        },
    )

    draft_template = {
        "schema_version": "translation-result/1.0",
        "case_id": case_id,
        "status": "partial",
        "status_reason": "Prepared; translation and contract fields still need to be completed.",
        "task_result": {
            "target_language": source_units.get("target_language"),
            "scope": {
                "mode": "unspecified",
                "required_unit_ids": [],
            },
            "translation_units": 0,
        },
        "artifacts": {
            "translation_markdown": "translation.md",
            "bilingual_markdown": "bilingual.md",
            "aligned_units": "translation-units.json",
            "evidence_map": "evidence-map.json",
            "source_blocks": "source-blocks.json",
            "glossary": "glossary.json",
            "quality_report": "translation-check.json",
        },
        "source_evidence": [],
        "unresolved": [],
        "conflicts": [],
        "uncertainty": [],
        "contract_fields": contract_template,
        "change_log": [],
    }
    write_json(output_dir / "draft-result.template.json", draft_template)

    preparation = {
        "schema_version": "translation-preparation/v1",
        "case_id": case_id,
        "status": "ready",
        "case_path": str(case_path),
        "case_sha256": sha256_file(case_path) if case_path.exists() else None,
        "task_path": str(task_path) if task_path.exists() else None,
        "task_sha256": sha256_file(task_path) if task_path.exists() else None,
        "input_root": str(input_root),
        "output_dir": str(output_dir),
        "work_dir": str(work_dir),
        "source": source,
        "output_contract": contract,
        "required_contract_fields": required_fields,
        "contract_field_details": details,
        "materials": materials,
        "source_audit_path": str(output_dir / "source-audit.json"),
        "visual_review_queue": source_audit["visual_review_queue"],
        "warnings": (
            list(source_units.get("notes", []))
            + source_audit["warnings"]
            + workspace_warnings
        ),
    }
    write_json(output_dir / "preparation.json", preparation)
    write_json(work_dir / "preparation.json", preparation)
    (output_dir / "case-brief.md").write_text(
        make_brief(
            case_id,
            task_text,
            contract,
            required_fields,
            source,
            source_units,
            materials,
            workspace_warnings,
        ),
        encoding="utf-8",
    )
    if task_path.exists():
        (output_dir / "task.md").write_text(task_text, encoding="utf-8")

    write_state(output_dir, work_dir / "translation-batches", "prepared")

    print(
        json.dumps(
            {
                "status": "ready",
                "case_id": case_id,
                "source": source,
                "required_contract_fields": required_fields,
                "unit_count": len(source_units.get("units", [])),
                "page_audit": str(output_dir / "source-audit.json"),
                "visual_review_pages": [
                    item["page"] for item in source_audit["visual_review_queue"]
                ],
                "source_blocks": str(source_blocks_path),
                "case_brief": str(output_dir / "case-brief.md"),
                "next": "Read case-brief.md, run init_translation.py, translate actual units, then finalize_case.py",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
