#!/usr/bin/env python3
"""Validate coverage, terminology, evidence basis, and protected scientific tokens."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from continuity_state import (
    sha256_file,
    translation_content_fingerprint,
    write_state,
)


MATH_PATTERNS = [
    re.compile(r"\$\$.+?\$\$", re.DOTALL),
    re.compile(r"(?<!\\)\$.+?(?<!\\)\$", re.DOTALL),
    re.compile(r"\\\(.+?\\\)", re.DOTALL),
    re.compile(r"\\\[.+?\\\]", re.DOTALL),
    re.compile(
        r"\\begin\{(?:equation|align|gather|multline)\*?\}.+?"
        r"\\end\{(?:equation|align|gather|multline)\*?\}",
        re.DOTALL,
    ),
]
LATEX_REFERENCE = re.compile(
    r"\\(?:cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|pageref)\*?"
    r"(?:\[[^\]]*\]){0,2}\{[^{}]+\}"
)
BRACKET_CITATION = re.compile(r"\[(?:\d+(?:\s*[-,;–—]\s*\d+)*)\]")
SUPERSCRIPT_CITATION = re.compile(r"[¹²³⁴⁵⁶⁷⁸⁹⁰]+(?:\s*[,–—-]\s*[¹²³⁴⁵⁶⁷⁸⁹⁰]+)*")
AUTHOR_YEAR_CITATION = re.compile(
    r"\([A-Z][A-Za-z'-]+(?:\s+et\s+al\.)?(?:,\s*|\s+)\d{4}[a-z]?(?:;\s*[^)]+)?\)"
)
URL_OR_DOI = re.compile(
    r"(?:https?://[^\s)>\]]*[^\s.,;:!?，。；：！？、)\]}>'\"]|"
    r"doi:\s*10\.\d{4,9}/[^\s,;\]\)]*[^\s.,;:!?，。；：！？、)\]}>'\"]|"
    r"10\.\d{4,9}/[^\s,;\]\)]*[^\s.,;:!?，。；：！？、)\]}>'\"])",
    re.IGNORECASE,
)
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:[eE][-+]?\d+)?(?:\s?%)?"
)
UNIT = re.compile(
    r"(?<![A-Za-z])(?:"
    r"(?:k|m|µ|μ|n)?"
    r"(?:Pa|Hz|Da|bp|kb|ppm|rpm|mol|cd|rad|sr|Gy|Sv|Wb|lm|lx|Bq|"
    r"mg|kg|µg|μg|ng|pg|mL|dL|µL|μL|mM|µM|μM|nM|pM|km|cm|mm|µm|μm|nm|"
    r"ms|µs|μs|ns|kV|mV|kHz|MHz|GHz|kDa|atm|kcal|kJ|J|K|Pa|bar|psi|"
    r"L|g|m|s|h|min|d)"
    r"(?:/(?:kg|L|mL|dL|m2|m3|h|min|s|g|mol))?"
    r")"
    r"(?![A-Za-z])"
    r"|°[CF]"
    r"|(?<!\w)%(?!\w)"
)
CROSS_REFERENCE = re.compile(
    r"\b(?P<label>Supplementary\s+(?:Fig(?:ure)?|Table|Section)|"
    r"Fig(?:ure)?s?|Tables?|Eq(?:uation)?s?|Sections?|Secs?|Appendices|Appendix)"
    r"\s*\.?\s*[（(]?(?P<identifier>(?:[A-Z]\.?\d+(?:\.\d+)*|"
    r"[A-Z]?\d+(?:\.\d+)*)[A-Za-z]?)[）)]?\b",
    re.IGNORECASE,
)
SECTION_SYMBOL_REFERENCE = re.compile(
    r"§\s*(?P<identifier>\d+(?:\.\d+)*[A-Za-z]?)"
)
NEGATION_CUE = re.compile(
    r"\b(?:not|no|never|without|neither|nor|none|excluding|absent|lack(?:s|ed|ing)?|"
    r"cannot|can't|failed\s+to|rather\s+than)\b",
    re.IGNORECASE,
)
NEGATION_TARGET = re.compile(r"不|未|无|非|没有|并非|不能|无法|否|排除|缺乏|而非")
REFERENCE_ENTRY = re.compile(
    r"(?:\bdoi:\s*10\.|https?://|arXiv:|\b(?:19|20)\d{2}\b.*\b\d+\s*[-–]\s*\d+\b)",
    re.IGNORECASE,
)
CJK = re.compile(r"[\u3400-\u9fff]")
HEDGING_CUE = re.compile(
    r"\b(?:may|might|could|suggest(?:s|ed|ing)?|indicate(?:s|d|ing)?|"
    r"likely|potential(?:ly)?|possible|possibly|probably|appear(?:s|ed)?|"
    r"seem(?:s|ed)?|tend(?:s|ed)?)\b",
    re.IGNORECASE,
)
HEDGING_TARGET = re.compile(
    r"可能|或许|也许|大概|似乎|看似|提示|表明|显示|估计|预测|有望|往往|通常|"
    r"倾向|潜在|或可"
)
RELATION_CUES = {
    "conditional": (
        re.compile(r"\b(?:if|unless|provided that|only when|when|where)\b", re.IGNORECASE),
        re.compile(r"如果|若|除非|只有当|仅当|在.{0,24}时|只要|前提"),
    ),
    "concessive": (
        re.compile(r"\b(?:although|though|despite|whereas|while|even if)\b", re.IGNORECASE),
        re.compile(r"虽然|尽管|即使|即便|然而|但是|但|而"),
    ),
    "causal": (
        re.compile(
            r"\b(?:because|due to|therefore|thus|hence|as a result|resulting in|"
            r"so that|leads? to)\b",
            re.IGNORECASE,
        ),
        re.compile(r"因为|由于|因此|所以|从而|导致|造成|以致|使得"),
    ),
}
ABBREVIATION_DOT = re.compile(
    r"\b(?:e\.g|i\.e|et al|vs|Fig|Figs|Eq|Eqs|Ref|Refs|Dr|Mr|Ms|No|approx)\.",
    re.IGNORECASE,
)
TABLE_DELIMITER = re.compile(r"\||\t")
PANEL_PAREN = re.compile(
    r"(?:^|[\s,;:.])[（(](?P<labels>[A-H](?:\s*[,–—/-]\s*[A-H])*)[）)]"
)
PANEL_ID = re.compile(
    r"\b(?:Figure|Fig\.?|Table)\s*\d+[A-H](?:\s*[,–—/-]\s*[A-H])?\b",
    re.IGNORECASE,
)
REFERENCE_STOP_HEADING = re.compile(
    r"^(?:appendix|appendices|supplementary information|supplementary material|"
    r"acknowledgements?|author contributions|data availability|code availability|"
    r"competing interests|funding|附录|补充材料|致谢|作者贡献|数据可用性|代码可用性|"
    r"利益冲突|资助)(?:\s+[A-Z0-9].*)?$",
    re.IGNORECASE,
)
VALID_STATUSES = {
    "translated",
    "preserved",
    "non_translatable",
    "skip",
    "pending",
    "unresolved",
}
CROSS_REFERENCE_LABELS = {
    "fig": (r"图", r"fig(?:ure)?", r"fig\."),
    "table": (r"表", r"tab(?:le)?", r"tab\."),
    "eq": (r"式", r"公式", r"eq(?:uation)?", r"eq\."),
    "section": (r"节", r"部分", r"sec(?:tion)?", r"§"),
    "appendix": (r"附录", r"appendix"),
    "supplementary": (
        r"补充(?:图|表|节)?",
        r"supplementary(?:\s+(?:fig(?:ure)?|table|section))?",
    ),
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))



def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_number(value: str) -> str:
    value = value.replace(",", "").replace(" ", "")
    if value.endswith("%"):
        return value
    try:
        number = float(value)
        return f"{number:.12g}"
    except ValueError:
        return value


def math_tokens(text: str) -> list[str]:
    matches: list[tuple[int, int, str]] = []
    for pattern in MATH_PATTERNS:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), normalize_space(match.group(0))))
    matches.sort()
    selected: list[str] = []
    last_end = -1
    for start, end, value in matches:
        if start >= last_end:
            selected.append(value)
            last_end = end
    return selected


def number_tokens(text: str) -> list[str]:
    return [normalize_number(match.group(0)) for match in NUMBER.finditer(text)]


def unit_tokens(text: str) -> list[str]:
    return [match.group(0).replace("μ", "µ") for match in UNIT.finditer(text)]


def sentence_count(text: str) -> int:
    """Approximate sentence boundaries while ignoring common abbreviations and URLs."""
    if not text.strip():
        return 0
    masked = ABBREVIATION_DOT.sub(" ABBR ", text)
    masked = URL_OR_DOI.sub(" LINK ", masked)
    masked = EMAIL.sub(" EMAIL ", masked)
    parts = [
        part.strip()
        for part in re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s|$)", masked)
        if part.strip()
    ]
    return max(1, len(parts))


def lexical_unit_count(text: str) -> int:
    """Count CJK characters and Latin word tokens as a coarse completeness signal."""
    return len(CJK.findall(text)) + len(
        re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", text)
    )


def table_like(text: str, kind: str = "body") -> bool:
    if kind == "table":
        return True
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    delimiter_rows = sum(1 for line in lines if TABLE_DELIMITER.search(line))
    if delimiter_rows >= 2:
        return True
    numeric_rows = sum(
        1
        for line in lines
        if len(re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d+)?%?", line)) >= 2
    )
    return numeric_rows >= 2 and numeric_rows >= max(2, len(lines) // 2)


def table_content_rows(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip())


def caption_panel_markers(text: str) -> list[str]:
    markers: list[str] = []
    for match in PANEL_PAREN.finditer(text):
        markers.extend(re.findall(r"[A-H]", match.group("labels")))
    markers.extend(PANEL_ID.findall(text))
    return list(dict.fromkeys(markers))


def target_has_panel_marker(target: str, marker: str) -> bool:
    if len(marker) == 1:
        return (
            re.search(
                rf"(?:[（(]\s*{re.escape(marker)}\s*[）)]|"
                rf"(?<![A-Za-z]){re.escape(marker)}(?![A-Za-z]))",
                target,
            )
            is not None
        )
    identifier_match = re.search(r"\d+[A-H]", marker, re.IGNORECASE)
    if identifier_match:
        return identifier_match.group(0).casefold() in target.casefold()
    return marker.casefold() in target.casefold()


def counts_are_preserved(
    source_values: list[str], target_values: list[str]
) -> tuple[bool, list[str]]:
    source_counts = Counter(source_values)
    target_counts = Counter(target_values)
    missing: list[str] = []
    for value, count in source_counts.items():
        if target_counts[value] < count:
            missing.append(value)
    return not missing, missing


def add_issue(
    issues: list[dict[str, Any]],
    severity: str,
    code: str,
    message: str,
    unit_id: str | None = None,
    evidence: Any = None,
) -> None:
    entry = {
        "severity": severity,
        "code": code,
        "message": message,
    }
    if unit_id:
        entry["unit_id"] = unit_id
    if evidence is not None:
        entry["evidence"] = evidence
    issues.append(entry)


def unit_map(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        units = value.get("units", [])
    else:
        units = value
    if not isinstance(units, list):
        raise ValueError("translation units must be a JSON array or an object with units[]")
    return [unit for unit in units if isinstance(unit, dict)]


def term_occurs(text: str, term: str) -> bool:
    term = term.strip()
    if not term:
        return False
    if re.fullmatch(r"[\x00-\x7f]+", term):
        pattern = (
            r"(?<![A-Za-z0-9])"
            + re.escape(term)
            + r"(?![A-Za-z0-9])"
        )
        if not term.endswith("s") and re.fullmatch(r"[A-Za-z][A-Za-z -]*", term):
            pattern = (
                r"(?<![A-Za-z0-9])"
                + re.escape(term)
                + r"(?:s|es)?(?![A-Za-z0-9])"
            )
        return re.search(pattern, text, flags=re.IGNORECASE) is not None
    return term.casefold() in text.casefold()


def target_term_occurs(text: str, term: str) -> bool:
    term = term.strip()
    if not term:
        return False
    if re.fullmatch(r"[\x00-\x7f]+", term):
        pattern = (
            r"(?<![A-Za-z0-9])"
            + re.escape(term)
            + r"(?![A-Za-z0-9])"
        )
        if not term.endswith("s") and re.fullmatch(r"[A-Za-z][A-Za-z -]*", term):
            pattern = (
                r"(?<![A-Za-z0-9])"
                + re.escape(term)
                + r"(?:s|es)?(?![A-Za-z0-9])"
            )
        return re.search(pattern, text, flags=re.IGNORECASE) is not None
    return term.casefold() in text.casefold()


def cross_reference_anchors(text: str) -> list[dict[str, str]]:
    anchors: list[dict[str, str]] = []
    for match in CROSS_REFERENCE.finditer(text):
        label = normalize_space(match.group("label")).casefold()
        if label.startswith("supplementary"):
            family = "supplementary"
        elif label.startswith(("fig", "figure")):
            family = "fig"
        elif label.startswith(("tab", "table")):
            family = "table"
        elif label.startswith(("eq", "equation")):
            family = "eq"
        elif label.startswith(("sec", "section")):
            family = "section"
        elif label.startswith(("appendix", "appendice")):
            family = "appendix"
        else:
            family = label
        anchors.append(
            {
                "source": normalize_space(match.group(0)),
                "family": family,
                "identifier": match.group("identifier"),
            }
        )
    for match in SECTION_SYMBOL_REFERENCE.finditer(text):
        anchors.append(
            {
                "source": normalize_space(match.group(0)),
                "family": "section",
                "identifier": match.group("identifier"),
            }
        )
    return anchors


def target_has_cross_reference(target: str, family: str, identifier: str) -> bool:
    labels = CROSS_REFERENCE_LABELS.get(family)
    if not labels:
        return identifier.casefold() in target.casefold()
    label_pattern = "(?:" + "|".join(labels) + ")"
    identifier_pattern = re.escape(identifier)
    prefix = (
        label_pattern
        + r"\s*[:：]?\s*[（(]?"
        + identifier_pattern
        + r"[）)]?"
    )
    suffix = (
        r"(?:第\s*)?[（(]?"
        + identifier_pattern
        + r"[）)]?\s*"
        + label_pattern
    )
    return (
        re.search(prefix, target, flags=re.IGNORECASE) is not None
        or re.search(suffix, target, flags=re.IGNORECASE) is not None
    )


def reference_section_unit_ids(source_units: dict[str, dict[str, Any]]) -> set[str]:
    ids: set[str] = set()
    in_references = False
    for unit in source_units.values():
        text = normalize_space(str(unit.get("text", ""))).casefold()
        kind = str(unit.get("kind", "body"))
        if kind == "heading" and re.fullmatch(
            r"(?:references?|bibliography|literature cited|works cited|参考文献)(?:\s+.*)?",
            text,
        ):
            in_references = True
            continue
        if in_references and kind == "heading" and REFERENCE_STOP_HEADING.search(text):
            in_references = False
            continue
        if in_references:
            ids.add(str(unit.get("id")))
    return ids
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-blocks", default="/app/output/source-blocks.json")
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--glossary", default="/app/output/glossary.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source_document = read_json(Path(args.source_blocks))
    translation_document = read_json(Path(args.translation))
    glossary_document = (
        read_json(Path(args.glossary)) if Path(args.glossary).exists() else {"terms": []}
    )
    source_units = {
        unit["id"]: unit
        for unit in source_document.get("units", [])
        if isinstance(unit, dict) and isinstance(unit.get("id"), str)
    }
    translated_units = unit_map(translation_document)
    reference_unit_ids = reference_section_unit_ids(source_units)
    issues: list[dict[str, Any]] = []
    scope = (
        translation_document.get("scope", {})
        if isinstance(translation_document, dict)
        else {}
    )
    scope_mode = str(scope.get("mode", "full")).lower() if isinstance(scope, dict) else "full"
    if scope_mode == "selected" and isinstance(scope, dict):
        required_ids = [
            unit_id
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        ]
        required_ids = list(dict.fromkeys(required_ids))
    else:
        scope_mode = "full"
        required_ids = list(source_units)
    required_set = set(required_ids)
    if scope_mode == "selected" and not required_ids:
        add_issue(
            issues,
            "error",
            "empty_scope",
            "Selected-translation scope has no required source units.",
        )

    if not source_units:
        add_issue(issues, "error", "source_empty", "No source units were found.")
    if not translated_units:
        add_issue(issues, "error", "translation_empty", "No translation units were found.")

    seen_ids: set[str] = set()
    translated_by_id: dict[str, dict[str, Any]] = {}
    for unit in translated_units:
        unit_id = unit.get("id")
        if not isinstance(unit_id, str) or not unit_id:
            add_issue(issues, "error", "missing_id", "A translation unit has no id.")
            continue
        if unit_id in seen_ids:
            add_issue(
                issues, "error", "duplicate_id", "Duplicate translation unit id.", unit_id
            )
            continue
        seen_ids.add(unit_id)
        translated_by_id[unit_id] = unit

    unknown_required = sorted(required_set - set(source_units))
    for unit_id in unknown_required:
        add_issue(
            issues,
            "error",
            "unknown_required_unit",
            "The declared translation scope contains an unknown source-unit id.",
            unit_id,
        )

    missing_ids = sorted(required_set - seen_ids)
    extra_ids = sorted(seen_ids - set(source_units))
    for unit_id in missing_ids:
        add_issue(
            issues,
            "error",
            "missing_unit",
            "Source unit is absent from translation.json.",
            unit_id,
        )
    for unit_id in extra_ids:
        add_issue(
            issues,
            "error",
            "unknown_unit",
            "Translation unit id does not exist in source-blocks.json.",
            unit_id,
        )

    accounted = 0
    nonempty_translated = 0
    basis_expected = 0
    basis_present = 0
    protected_source_total = 0
    protected_target_total = 0
    glossary_expected = 0
    glossary_satisfied = 0
    unexpected_number_count = 0
    sentence_pairs_checked = 0
    sentence_retention_sum = 0.0
    table_units_checked = 0
    caption_units_checked = 0
    pending_ids: list[str] = []
    missing_basis_ids: list[str] = []

    for unit_id in required_ids:
        source_unit = source_units.get(unit_id)
        if source_unit is None:
            continue
        target_unit = translated_by_id.get(unit_id)
        if target_unit is None:
            continue
        source_text = str(source_unit.get("text", ""))
        target_text = str(target_unit.get("translation", "")).strip()
        status = str(target_unit.get("status", "translated")).lower()
        basis = normalize_space(str(target_unit.get("basis", "")))
        source_recorded = target_unit.get("source")

        if status not in VALID_STATUSES:
            add_issue(
                issues,
                "error",
                "invalid_status",
                f"Unsupported translation status {status!r}.",
                unit_id,
            )
        if source_recorded is None:
            add_issue(
                issues,
                "error",
                "source_missing",
                "The translation unit does not preserve its source text.",
                unit_id,
            )
        elif normalize_space(str(source_recorded)) != normalize_space(source_text):
            add_issue(
                issues,
                "error",
                "source_drift",
                "The recorded source text differs from source-blocks.json.",
                unit_id,
            )

        if status == "skip" and source_text.strip():
            add_issue(
                issues,
                "error",
                "skip_not_allowed",
                "A non-empty extracted source unit cannot be skipped.",
                unit_id,
            )
        if not target_text:
            add_issue(
                issues,
                "error",
                "empty_translation",
                "Every required unit must contain target text, including preserved and non-translatable material.",
                unit_id,
            )
        if status in {"pending", "unresolved"}:
            pending_ids.append(unit_id)
            add_issue(
                issues,
                "error",
                "unresolved_unit",
                "The unit is explicitly pending or unresolved.",
                unit_id,
            )
        if status != "skip":
            basis_expected += 1
            if not basis:
                missing_basis_ids.append(unit_id)
                add_issue(
                    issues,
                    "error",
                    "basis_missing",
                    "Record a concise translation basis, terminology decision, and preservation evidence.",
                    unit_id,
                )
            else:
                basis_present += 1
        if target_text:
            nonempty_translated += 1
        if target_text:
            accounted += 1
        if not target_text:
            continue

        source_math = math_tokens(source_text)
        target_math = math_tokens(target_text)
        ok, missing = counts_are_preserved(source_math, target_math)
        if not ok:
            add_issue(
                issues,
                "error",
                "math_not_preserved",
                "Mathematical expressions or equation text are missing from the translation.",
                unit_id,
                missing[:20],
            )

        source_citations = BRACKET_CITATION.findall(source_text) + LATEX_REFERENCE.findall(
            source_text
        )
        source_citations += SUPERSCRIPT_CITATION.findall(source_text)
        source_citations += AUTHOR_YEAR_CITATION.findall(source_text)
        target_citations = BRACKET_CITATION.findall(target_text) + LATEX_REFERENCE.findall(
            target_text
        )
        target_citations += SUPERSCRIPT_CITATION.findall(target_text)
        target_citations += AUTHOR_YEAR_CITATION.findall(target_text)
        ok, missing = counts_are_preserved(
            [normalize_space(value) for value in source_citations],
            [normalize_space(value) for value in target_citations],
        )
        if not ok:
            add_issue(
                issues,
                "error",
                "citation_not_preserved",
                "Citation markers or cross-reference commands are missing from the translation.",
                unit_id,
                missing[:20],
            )

        source_links = URL_OR_DOI.findall(source_text) + EMAIL.findall(source_text)
        target_links = URL_OR_DOI.findall(target_text) + EMAIL.findall(target_text)
        ok, missing = counts_are_preserved(source_links, target_links)
        if not ok:
            add_issue(
                issues,
                "error",
                "link_not_preserved",
                "URL, DOI, or email evidence is missing from the translation.",
                unit_id,
                missing[:20],
            )

        source_numbers = number_tokens(source_text)
        target_numbers = number_tokens(target_text)
        protected_source_total += len(source_numbers)
        protected_target_total += min(
            len(target_numbers), max(len(source_numbers), len(target_numbers))
        )
        source_number_counts = Counter(source_numbers)
        target_number_counts = Counter(target_numbers)
        number_deltas = {
            value: target_number_counts[value] - count
            for value, count in source_number_counts.items()
            if target_number_counts[value] < count
        }
        if number_deltas:
            add_issue(
                issues,
                "error",
                "number_not_preserved",
                "One or more numeric values are missing or occur fewer times in the translation.",
                unit_id,
                number_deltas,
            )

        unexpected_number_deltas = {
            value: target_number_counts[value] - count
            for value, count in source_number_counts.items()
            if target_number_counts[value] > count
        }
        unexpected_number_deltas.update(
            {
                value: count
                for value, count in target_number_counts.items()
                if value not in source_number_counts
            }
        )
        if unexpected_number_deltas:
            unexpected_number_count += sum(unexpected_number_deltas.values())
            add_issue(
                issues,
                "warning",
                "number_added",
                "The translation contains numeric values or extra occurrences that are absent from this source unit; verify that no value was introduced or duplicated.",
                unit_id,
                unexpected_number_deltas,
            )

        source_units_text = unit_tokens(source_text)
        target_units_text = unit_tokens(target_text)
        ok, missing_units = counts_are_preserved(source_units_text, target_units_text)
        if not ok:
            add_issue(
                issues,
                "error",
                "unit_not_preserved",
                "One or more scientific units are missing from the translation.",
                unit_id,
                missing_units[:20],
            )

        source_anchors = cross_reference_anchors(source_text)
        for anchor in source_anchors:
            if not target_has_cross_reference(
                target_text, anchor["family"], anchor["identifier"]
            ):
                add_issue(
                    issues,
                    "error",
                    "cross_reference_not_preserved",
                    "A figure, table, equation, section, or appendix cross-reference is missing.",
                    unit_id,
                    anchor["source"],
                )

        kind = str(source_unit.get("kind", "body"))
        reference_like = bool(REFERENCE_ENTRY.search(source_text))
        reference_like = reference_like or unit_id in reference_unit_ids

        if NEGATION_CUE.search(source_text) and not NEGATION_TARGET.search(target_text):
            add_issue(
                issues,
                "warning",
                "negation_cue_absent",
                "The source contains a negation cue; verify that the target preserves its scope.",
                unit_id,
            )
        if HEDGING_CUE.search(source_text) and not HEDGING_TARGET.search(target_text):
            add_issue(
                issues,
                "warning",
                "hedging_cue_absent",
                "The source contains epistemic hedging; verify that the target has not strengthened a possibility into a fact.",
                unit_id,
            )
        for family, (source_cue, target_cue) in RELATION_CUES.items():
            if source_cue.search(source_text) and not target_cue.search(target_text):
                add_issue(
                    issues,
                    "warning",
                    f"{family}_cue_absent",
                    "A source logical relation cue may be missing; preserve the same conditional, concessive, or causal relation.",
                    unit_id,
                )

        prose_like = kind in {"body", "caption"} and not reference_like
        if prose_like:
            source_sentences = sentence_count(source_text)
            target_sentences = sentence_count(target_text)
            if source_sentences > 0 and target_sentences > 0:
                sentence_pairs_checked += 1
                sentence_retention_sum += min(
                    1.0, target_sentences / source_sentences
                )
            if source_sentences >= 3 and target_sentences <= source_sentences // 2:
                add_issue(
                    issues,
                    "warning",
                    "sentence_boundaries_collapsed",
                    "The translation has substantially fewer sentence boundaries than the source; verify that no sentence was summarized or omitted.",
                    unit_id,
                    {
                        "source_sentences": source_sentences,
                        "target_sentences": target_sentences,
                    },
                )
            source_words = len(
                re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", source_text)
            )
            target_units = lexical_unit_count(target_text)
            if kind == "body" and source_words >= 50:
                ratio = target_units / source_words
                if ratio < 0.4:
                    add_issue(
                        issues,
                        "error",
                        "summary_substitution_risk",
                        "The target is far too short relative to this source paragraph; translate the complete paragraph instead of summarizing it.",
                        unit_id,
                        {
                            "source_words": source_words,
                            "target_lexical_units": target_units,
                            "ratio": round(ratio, 3),
                        },
                    )
                elif ratio < 0.6:
                    add_issue(
                        issues,
                        "warning",
                        "translation_may_be_summary",
                        "The target is short relative to this source paragraph; compare it sentence by sentence and restore any omitted content.",
                        unit_id,
                        {
                            "source_words": source_words,
                            "target_lexical_units": target_units,
                            "ratio": round(ratio, 3),
                        },
                    )

        if table_like(source_text, kind):
            table_units_checked += 1
            source_rows = table_content_rows(source_text)
            target_rows = table_content_rows(target_text)
            source_has_delimiter = TABLE_DELIMITER.search(source_text) is not None
            target_has_delimiter = TABLE_DELIMITER.search(target_text) is not None
            if target_rows < max(1, source_rows // 2) or (
                source_has_delimiter and not target_has_delimiter
            ):
                add_issue(
                    issues,
                    "warning",
                    "table_structure_changed",
                    "A table-like source unit may have been flattened into prose; preserve row order, column labels, cell values, and units.",
                    unit_id,
                    {"source_rows": source_rows, "target_rows": target_rows},
                )

        if kind == "caption":
            caption_units_checked += 1
            for marker in caption_panel_markers(source_text):
                if not target_has_panel_marker(target_text, marker):
                    add_issue(
                        issues,
                        "warning",
                        "caption_panel_missing",
                        "A figure/table panel identifier in the caption is absent from the translation.",
                        unit_id,
                        marker,
                    )

        target_language = (
            str(translation_document.get("target_language", ""))
            if isinstance(translation_document, dict)
            else ""
        )
        if target_language.lower().startswith("zh"):
            latin_words = re.findall(r"[A-Za-z]{2,}", source_text)
            cjk_count = len(CJK.findall(target_text))
            prose_like = kind in {"heading", "caption", "body"}
            if (
                prose_like
                and not reference_like
                and (
                    cjk_count == 0
                    and (len(latin_words) >= 2 or (kind == "heading" and latin_words))
                )
            ):
                add_issue(
                    issues,
                    "error",
                    "target_language_missing",
                    "A language-bearing unit has no target-language text; use preserved/non_translatable only for justified non-prose material.",
                    unit_id,
                )
            elif (
                not reference_like
                and len(source_text) >= 120
                and cjk_count < max(12, len(source_text) // 10)
            ):
                add_issue(
                    issues,
                    "warning",
                    "target_language_sparse",
                    "The translation contains little Chinese text for a long source unit.",
                    unit_id,
                )

    glossary_terms: list[dict[str, Any]] = []
    rejected_statuses = {"candidate", "rejected", "unconfirmed"}
    for term in glossary_document.get("terms", []):
        if not isinstance(term, dict):
            continue
        source_term = str(term.get("source", "")).strip()
        target_term = str(term.get("target", "")).strip()
        term_status = str(term.get("status", "confirmed")).strip().lower()
        if source_term and target_term and term_status not in rejected_statuses:
            glossary_terms.append(term)

    for unit_id in required_ids:
        source_unit = source_units.get(unit_id)
        target_unit = translated_by_id.get(unit_id)
        if source_unit is None or target_unit is None:
            continue
        source_text = str(source_unit.get("text", ""))
        target_text = str(target_unit.get("translation", ""))
        if unit_id in reference_unit_ids:
            continue
        for term in glossary_terms:
            source_term = str(term.get("source", "")).strip()
            if not term_occurs(source_text, source_term):
                continue
            glossary_expected += 1
            accepted_targets = [str(term.get("target", "")).strip()]
            aliases = term.get("accepted_targets", [])
            if isinstance(aliases, list):
                accepted_targets.extend(str(alias).strip() for alias in aliases)
            if any(target_term_occurs(target_text, value) for value in accepted_targets):
                glossary_satisfied += 1
            else:
                add_issue(
                    issues,
                    "error",
                    "glossary_term_missing",
                    (
                        f"Confirmed source term {source_term!r} requires target "
                        f"{accepted_targets[0]!r} in this unit."
                    ),
                    unit_id,
                    {"accepted_targets": accepted_targets},
                )

    candidate_count = sum(
        1
        for term in glossary_document.get("terms", [])
        if isinstance(term, dict)
        and str(term.get("status", "candidate")).lower() in rejected_statuses
        and str(term.get("source", "")).strip()
    )
    if candidate_count and not glossary_terms:
        add_issue(
            issues,
            "error",
            "glossary_not_confirmed",
            "Glossary candidates exist but no terminology has been confirmed. Confirm source-grounded term targets before claiming success.",
        )

    error_count = sum(issue["severity"] == "error" for issue in issues)
    warning_count = sum(issue["severity"] == "warning" for issue in issues)
    accepted = (
        error_count == 0
        and accounted == len(required_ids)
        and (not args.strict or warning_count == 0)
    )
    report = {
        "schema_version": "translation-check/v2",
        "case_id": source_document.get("case_id"),
        "status": "success" if accepted else "partial",
        "scope_mode": scope_mode,
        "source_unit_count": len(required_ids),
        "total_source_unit_count": len(source_units),
        "translated_unit_count": accounted,
        "nonempty_translation_unit_count": nonempty_translated,
        "coverage": round(accounted / len(required_ids), 4) if required_ids else 0.0,
        "nonempty_translation_coverage": (
            round(nonempty_translated / len(required_ids), 4) if required_ids else 0.0
        ),
        "error_count": error_count,
        "warning_count": warning_count,
        "strict": args.strict,
        "content_fingerprints": {
            "source_blocks_sha256": sha256_file(Path(args.source_blocks)),
            "translation_content_sha256": translation_content_fingerprint(
                translation_document
            ),
        },
        "issues": issues,
        "metrics": {
            "basis_coverage": (
                round(basis_present / basis_expected, 4) if basis_expected else 1.0
            ),
            "glossary_consistency_rate": (
                round(glossary_satisfied / glossary_expected, 4)
                if glossary_expected
                else 1.0
            ),
            "glossary_expected_unit_terms": glossary_expected,
            "glossary_satisfied_unit_terms": glossary_satisfied,
            "protected_number_occurrences": protected_source_total,
            "protected_number_occurrences_retained": min(
                protected_target_total, protected_source_total
            ),
            "unexpected_number_occurrences": unexpected_number_count,
            "sentence_pairs_checked": sentence_pairs_checked,
            "sentence_retention_rate": (
                round(sentence_retention_sum / sentence_pairs_checked, 4)
                if sentence_pairs_checked
                else 1.0
            ),
            "table_units_checked": table_units_checked,
            "caption_units_checked": caption_units_checked,
        },
        "pending_units": pending_ids,
        "missing_basis_units": missing_basis_ids,
        "acceptance": {
            "all_units_present": not missing_ids and not extra_ids,
            "all_required_units_accounted": accounted == len(required_ids),
            "protected_tokens_preserved": not any(
                issue["code"].endswith("_not_preserved") for issue in issues
            ),
            "basis_complete": not missing_basis_ids,
            "glossary_consistent": glossary_expected == glossary_satisfied,
            "glossary_terms_confirmed": len(glossary_terms),
            "glossary_terms_candidate": candidate_count,
            "semantic_warnings_require_review": warning_count,
            "warnings_require_review": warning_count,
        },
    }
    target = output_dir / "translation-check.json"
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    inferred_batch_dir = output_dir.parent / "work" / "translation-batches"
    write_state(output_dir, inferred_batch_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
