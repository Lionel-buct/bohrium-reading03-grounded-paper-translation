#!/usr/bin/env python3
"""Initialize glossary and translation workspaces from extracted source units."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from continuity_state import write_state


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "of",
    "on",
    "or",
    "that",
    "the",
    "their",
    "this",
    "to",
    "was",
    "were",
    "with",
}
REFERENCE_HEADINGS = {
    "references",
    "reference list",
    "bibliography",
    "literature cited",
    "works cited",
    "参考文献",
}
POST_REFERENCE_HEADINGS = {
    "appendix",
    "appendices",
    "supplementary information",
    "supplementary material",
    "acknowledgements",
    "acknowledgments",
    "author contributions",
    "data availability",
    "code availability",
    "competing interests",
    "funding",
    "附录",
    "补充材料",
    "致谢",
    "作者贡献",
    "数据可用性",
    "代码可用性",
    "利益冲突",
    "资助",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def acronym_candidates(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for match in re.finditer(r"\b[A-Z][A-Z0-9]{1,9}(?:-[A-Z0-9]+){0,3}\b", text):
        value = match.group(0)
        if value not in {"THE", "AND", "FOR", "WITH", "FROM"}:
            counts[value] += 1
    return counts


def defined_term_candidates(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    patterns = [
        r"(?P<term>[A-Za-z][A-Za-z -]{2,60})\s*\((?P<acronym>[A-Z][A-Z0-9-]{1,9})\)",
        r"(?P<term>[\u4e00-\u9fff]{2,20})\s*[（(](?P<acronym>[A-Z][A-Z0-9-]{1,9})[）)]",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            term = re.sub(r"\s+", " ", match.group("term")).strip(" ,;:")
            acronym = match.group("acronym")
            counts[f"{term} ({acronym})"] += 1
    return counts


def repeated_phrase_candidates(text: str) -> Counter[str]:
    """Find repeated 2-4 word technical phrases without a domain-specific dictionary."""
    counts: Counter[str] = Counter()
    for sentence in re.split(r"(?<=[.!?。！？])\s+|\n+", text):
        words = re.findall(r"[A-Za-z][A-Za-z0-9'-]*", sentence)
        for size in range(2, 5):
            for start in range(0, max(0, len(words) - size + 1)):
                phrase_words = words[start : start + size]
                lowered = [word.casefold() for word in phrase_words]
                if lowered[0] in STOPWORDS or lowered[-1] in STOPWORDS:
                    continue
                if all(word in STOPWORDS for word in lowered):
                    continue
                if any(re.fullmatch(r"[A-Z0-9-]{2,}", word) for word in phrase_words):
                    phrase = " ".join(phrase_words)
                    counts[phrase] += 1
                    continue
                phrase = " ".join(phrase_words)
                if any(char.isupper() for char in phrase[1:]):
                    counts[phrase] += 1
    return counts


def term_record(source: str, count: int, candidate_type: str) -> dict[str, Any]:
    return {
        "source": source,
        "aliases": [],
        "target": "",
        "count": count,
        "status": "candidate",
        "candidate_type": candidate_type,
        "scope": "paper",
        "note": "Confirm from source context before translating; then set status to confirmed.",
    }


def heading_key(text: str) -> str:
    value = re.sub(r"^\s*#{1,6}\s*", "", text).strip().casefold()
    value = re.sub(r"\s+", " ", value)
    return value.rstrip(".:：")


def is_reference_heading(text: str) -> bool:
    key = heading_key(text)
    return any(
        key == heading or key.startswith(f"{heading} ")
        for heading in REFERENCE_HEADINGS
    )


def starts_post_reference_section(text: str) -> bool:
    key = heading_key(text)
    return any(
        key == heading or key.startswith(f"{heading} ")
        for heading in POST_REFERENCE_HEADINGS
    )


def automatic_preservation(
    unit: dict[str, Any], in_references: bool
) -> tuple[str, str, str] | None:
    text = str(unit.get("text", "") or "")
    kind = str(unit.get("kind", "body") or "body")
    if not text.strip() or kind == "heading":
        return None
    if in_references:
        return (
            "preserved",
            "Bibliographic reference retained verbatim so author order, year, journal, volume, pages, and DOI remain exact.",
            "Reference entry preserved by default; translate only when the task explicitly requests it.",
        )
    if kind == "equation" and len(re.findall(r"[A-Za-z]{3,}", text)) <= 2:
        return (
            "preserved",
            "Mathematical notation retained verbatim; symbols, indices, and operators were not paraphrased.",
            "Equation-level unit preserved from the source.",
        )
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-blocks", default="/app/output/source-blocks.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--target-language", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    source_path = Path(args.source_blocks)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source = read_json(source_path)
    if not isinstance(source, dict) or source.get("status") == "failed":
        raise SystemExit("source-blocks.json is missing or failed")

    units = [unit for unit in source.get("units", []) if isinstance(unit, dict)]
    target_language = args.target_language or source.get("target_language") or "zh-CN"

    translation_units: list[dict[str, Any]] = []
    auto_preserved = 0
    in_references = False
    for unit in units:
        text = str(unit.get("text", "") or "")
        is_heading = str(unit.get("kind", "body")) == "heading"
        if is_heading and is_reference_heading(text):
            in_references = True
        elif in_references and is_heading and starts_post_reference_section(text):
            in_references = False

        preserved = automatic_preservation(unit, in_references)
        status = preserved[0] if preserved else "pending"
        translation_text = text if preserved else ""
        basis = preserved[1] if preserved else ""
        notes = preserved[2] if preserved else ""
        if preserved:
            auto_preserved += 1
        translation_units.append(
            {
                "id": unit["id"],
                "page": unit.get("page"),
                "source_ref": unit.get("source_ref"),
                "kind": unit.get("kind", "body"),
                "source": text,
                "translation": translation_text,
                "status": status,
                "notes": notes,
                "basis": basis,
            }
        )

    translation = {
        "schema_version": "aligned-translation/v1",
        "case_id": source.get("case_id"),
        "source_sha256": source.get("source_sha256"),
        "target_language": target_language,
        "scope": {
            "mode": "full",
            "required_unit_ids": [unit["id"] for unit in units],
        },
        "instructions": (
            "Translate every required unit faithfully. Keep the exact source text, record a "
            "concise basis for each completed segment, and preserve citations, cross-references, "
            "equations, numbers, units, identifiers, negation, hedging, and scope."
        ),
        "units": translation_units,
    }

    target = output_dir / "translation.json"
    if target.exists() and not args.force:
        target = output_dir / "translation-template.json"
    target.write_text(
        json.dumps(translation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    all_text = "\n".join(str(unit.get("text", "")) for unit in units)
    defined_terms = defined_term_candidates(all_text)
    acronyms = acronym_candidates(all_text)
    repeated_phrases = repeated_phrase_candidates(all_text)

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    sources: list[tuple[str, int, str]] = []
    sources.extend((term, count, "defined_term") for term, count in defined_terms.items())
    sources.extend(
        (term, count, "acronym")
        for term, count in acronyms.items()
        if count >= 2 or term in defined_terms
    )
    sources.extend(
        (term, count, "repeated_phrase")
        for term, count in repeated_phrases.items()
        if count >= 2
    )
    sources.sort(key=lambda item: (-item[1], item[0].casefold()))
    for term, count, candidate_type in sources:
        key = term.casefold()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(term_record(term, count, candidate_type))
        if len(candidates) >= 100:
            break

    glossary = {
        "schema_version": "translation-glossary/v1",
        "case_id": source.get("case_id"),
        "source_sha256": source.get("source_sha256"),
        "target_language": target_language,
        "rules": [
            "Use one confirmed target term for each source concept across the full paper.",
            "Keep gene names, protein names, formulas, software names, and identifiers unchanged unless source evidence says otherwise.",
            "Confirm candidates before translating; confirmed terms are enforced by check_translation.py.",
            "Record an alternative only when the source itself uses inconsistent terminology.",
        ],
        "terms": candidates,
        "metrics": {
            "candidate_count": len(candidates),
            "confirmed_count": 0,
        },
    }
    glossary_path = output_dir / "glossary.json"
    if glossary_path.exists() and not args.force:
        glossary_path = output_dir / "glossary-candidates.json"
    glossary_path.write_text(
        json.dumps(glossary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if target == output_dir / "translation.json":
        inferred_batch_dir = output_dir.parent / "work" / "translation-batches"
        write_state(output_dir, inferred_batch_dir, "initialized")

    print(
        json.dumps(
            {
                "status": "success",
                "translation": str(target),
                "glossary": str(glossary_path),
                "units": len(units),
                "auto_preserved_units": auto_preserved,
                "glossary_candidates": len(candidates),
                "target_language": target_language,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
