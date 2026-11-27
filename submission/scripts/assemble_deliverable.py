#!/usr/bin/env python3
"""Build clean, bilingual, glossary, and evidence-linked translation deliverables."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_units(value: Any) -> list[dict[str, Any]]:
    units = value.get("units", []) if isinstance(value, dict) else value
    if not isinstance(units, list):
        raise ValueError("translation.json must contain a units array")
    return [unit for unit in units if isinstance(unit, dict)]


def strip_heading_markers(value: str) -> str:
    return re.sub(r"^\s*#{1,6}\s*", "", value).strip()


def markdown_cell(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text.replace("|", "\\|") or "-"


def excerpt(value: str, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", value).strip()
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-blocks", default="/app/output/source-blocks.json")
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--glossary", default="/app/output/glossary.json")
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source_document = read_json(Path(args.source_blocks))
    translation_document = read_json(Path(args.translation))
    glossary_path = Path(args.glossary)
    glossary_document = (
        read_json(glossary_path) if glossary_path.exists() else {"terms": []}
    )
    case_path = Path(args.case_json)
    case = read_json(case_path) if case_path.exists() else {}

    source_units = source_document.get("units", [])
    target_units = load_units(translation_document)
    scope = (
        translation_document.get("scope", {})
        if isinstance(translation_document, dict)
        else {}
    )
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        required_ids = {
            unit_id
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        }
    else:
        required_ids = {
            unit.get("id") for unit in source_units if isinstance(unit.get("id"), str)
        }
    target_by_id = {
        unit["id"]: unit for unit in target_units if isinstance(unit.get("id"), str)
    }

    title = args.title or case.get("title_zh") or case.get("title")
    title = strip_heading_markers(str(title or "文献译文"))

    clean_lines = [f"# {title}", ""]
    bilingual_lines = [f"# {title}（双语对照）", ""]
    evidence_segments: list[dict[str, Any]] = []
    current_page: int | None = None
    unresolved = 0

    for index, source_unit in enumerate(source_units, start=1):
        unit_id = source_unit.get("id")
        if not isinstance(unit_id, str) or unit_id not in required_ids:
            continue
        page = int(source_unit.get("page", 1))
        target = target_by_id.get(unit_id, {})
        source_text = str(source_unit.get("text", "")).strip()
        translated = str(target.get("translation", "")).strip()
        status = str(target.get("status", "pending")).strip().lower()
        basis = str(target.get("basis", "")).strip()
        notes = str(target.get("notes", "")).strip()
        source_ref = str(source_unit.get("source_ref", f"p.{page}"))
        kind = str(source_unit.get("kind", "body"))

        if not translated:
            if status in {"skip", "non_translatable"}:
                translated = source_text
                status = "preserved"
            else:
                unresolved += 1
                translated = "[未完成翻译，请依据原文继续处理]"
                status = "unresolved"

        display_translated = (
            strip_heading_markers(translated) if kind == "heading" else translated
        )

        if page != current_page:
            clean_lines.extend([f"<!-- source page {page} -->", ""])
            current_page = page

        if kind == "heading":
            clean_lines.extend([f"## {display_translated}", ""])
        elif kind == "caption":
            clean_lines.extend([f"**{display_translated}**", ""])
        elif kind == "equation":
            clean_lines.extend([display_translated, ""])
        else:
            clean_lines.extend([display_translated, ""])

        segment_id = f"t{index:04d}"
        bilingual_lines.extend(
            [
                f"## {segment_id} · {source_ref}",
                "",
                f"**结构**：`{kind}`  ",
                f"**状态**：`{status}`",
                "",
                "**原文**",
                "",
                source_text,
                "",
                "**译文**",
                "",
                display_translated,
                "",
            ]
        )
        if basis:
            bilingual_lines.extend([f"> 译法依据：{basis}", ""])
        if notes:
            bilingual_lines.extend([f"> 备注：{notes}", ""])

        evidence_segments.append(
            {
                "segment_id": segment_id,
                "unit_id": unit_id,
                "page": page,
                "source_ref": source_ref,
                "kind": kind,
                "status": status,
                "basis": basis,
                "evidence": f"source unit {unit_id}",
                "source_char_count": len(source_text),
                "translation_char_count": len(translated),
                "source_sha256_hint": source_document.get("source_sha256"),
            }
        )

    clean_path = output_dir / "translation.md"
    bilingual_path = output_dir / "bilingual.md"
    clean_path.write_text("\n".join(clean_lines).rstrip() + "\n", encoding="utf-8")
    bilingual_path.write_text(
        "\n".join(bilingual_lines).rstrip() + "\n", encoding="utf-8"
    )

    normalized_units = {
        "schema_version": "aligned-translation/v1",
        "case_id": source_document.get("case_id"),
        "source_sha256": source_document.get("source_sha256"),
        "target_language": translation_document.get("target_language", "zh-CN"),
        "units": target_units,
    }
    units_path = output_dir / "translation-units.json"
    units_path.write_text(
        json.dumps(normalized_units, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    evidence_map = {
        "schema_version": "translation-evidence-map/v1",
        "case_id": source_document.get("case_id"),
        "source_path": source_document.get("source_path"),
        "source_sha256": source_document.get("source_sha256"),
        "source_pages": source_document.get("page_count"),
        "required_unit_count": len(required_ids),
        "translated_segments": len(evidence_segments) - unresolved,
        "accounted_segments": len(evidence_segments),
        "unresolved_segments": unresolved,
        "segments": evidence_segments,
    }
    evidence_path = output_dir / "evidence-map.json"
    evidence_path.write_text(
        json.dumps(evidence_map, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    glossary_lines = [
        f"# 术语表：{title}",
        "",
        "| 原文术语 | 固定译名 | 出现次数 | 状态 | 备注 |",
        "|---|---|---:|---|---|",
    ]
    for term in glossary_document.get("terms", []):
        if not isinstance(term, dict) or not str(term.get("source", "")).strip():
            continue
        glossary_lines.append(
            "| "
            + " | ".join(
                [
                    markdown_cell(term.get("source")),
                    markdown_cell(term.get("target")),
                    markdown_cell(term.get("count")),
                    markdown_cell(term.get("status")),
                    markdown_cell(term.get("note")),
                ]
            )
            + " |"
        )
    glossary_md_path = output_dir / "glossary.md"
    glossary_md_path.write_text(
        "\n".join(glossary_lines) + "\n", encoding="utf-8"
    )

    check_path = output_dir / "translation-check.json"
    check = read_json(check_path) if check_path.exists() else {}
    warning_issues = [
        issue
        for issue in check.get("issues", [])
        if isinstance(issue, dict) and issue.get("severity") == "warning"
    ]
    source_by_id = {
        unit.get("id"): unit
        for unit in source_units
        if isinstance(unit, dict) and unit.get("id")
    }
    confirmation_lines = [
        f"# Human confirmation list: {title}",
        "",
        (
            "This file lists automated semantic-risk warnings. A warning is not a "
            "confirmed mistranslation; compare the cited source and target before release."
        ),
        "",
    ]
    if warning_issues:
        for index, issue in enumerate(warning_issues, start=1):
            unit_id = str(issue.get("unit_id", "") or "")
            source_unit = source_by_id.get(unit_id, {})
            target_unit = target_by_id.get(unit_id, {})
            confirmation_lines.extend(
                [
                    f"## {index}. `{issue.get('code', 'warning')}` · `{unit_id or 'case'}`",
                    "",
                    f"- Source anchor: {source_unit.get('source_ref', 'not available')}",
                    f"- Check: {issue.get('message', '')}",
                ]
            )
            evidence = issue.get("evidence")
            if evidence is not None:
                confirmation_lines.append(
                    "- Evidence: `"
                    + excerpt(json.dumps(evidence, ensure_ascii=False), 300)
                    + "`"
                )
            if source_unit:
                confirmation_lines.extend(
                    [
                        "",
                        "**Source excerpt**",
                        "",
                        excerpt(str(source_unit.get("text", ""))),
                        "",
                        "**Target excerpt**",
                        "",
                        excerpt(str(target_unit.get("translation", ""))),
                        "",
                    ]
                )
    else:
        confirmation_lines.extend(
            [
                "No automated semantic-risk warnings were raised.",
                "",
                "This does not prove literary quality or resolve every pronoun, scope, or OCR ambiguity; spot-check representative headings, body paragraphs, captions, tables, and equations.",
            ]
        )
    confirmation_path = output_dir / "human-confirmation.md"
    confirmation_path.write_text(
        "\n".join(confirmation_lines).rstrip() + "\n", encoding="utf-8"
    )

    print(
        json.dumps(
            {
                "status": "success" if unresolved == 0 else "partial",
                "translation_markdown": str(clean_path),
                "bilingual_markdown": str(bilingual_path),
                "glossary_markdown": str(glossary_md_path),
                "human_confirmation_markdown": str(confirmation_path),
                "evidence_map": str(evidence_path),
                "segments": len(evidence_segments),
                "unresolved": unresolved,
            },
            ensure_ascii=False,
        )
    )
    return 0 if unresolved == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
