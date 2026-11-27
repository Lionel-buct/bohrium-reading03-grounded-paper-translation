#!/usr/bin/env python3
"""Produce measurable quality evidence and an optional fair baseline comparison."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from check_translation import (
    AUTHOR_YEAR_CITATION,
    BRACKET_CITATION,
    LATEX_REFERENCE,
    SUPERSCRIPT_CITATION,
    URL_OR_DOI,
    cross_reference_anchors,
    math_tokens,
    number_tokens,
    term_occurs,
    target_term_occurs,
    unit_tokens,
)
from contract_utils import find_contract


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_units(value: Any) -> list[dict[str, Any]]:
    units = value.get("units", []) if isinstance(value, dict) else value
    if not isinstance(units, list):
        raise ValueError("translation must be an array or an object with units[]")
    return [unit for unit in units if isinstance(unit, dict)]


def required_ids(source_document: Any, translation_document: Any) -> list[str]:
    all_ids = [
        str(unit["id"])
        for unit in source_document.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    ]
    scope = (
        translation_document.get("scope", {})
        if isinstance(translation_document, dict)
        else {}
    )
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        declared = {
            str(unit_id)
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        }
        return [unit_id for unit_id in all_ids if unit_id in declared]
    return all_ids


def citation_tokens(text: str) -> list[str]:
    values = BRACKET_CITATION.findall(text) + LATEX_REFERENCE.findall(text)
    values += SUPERSCRIPT_CITATION.findall(text)
    values += AUTHOR_YEAR_CITATION.findall(text)
    return values


def cross_reference_tokens(text: str) -> list[str]:
    return [anchor["source"] for anchor in cross_reference_anchors(text)]


def protected_tokens(text: str) -> dict[str, list[str]]:
    return {
        "math": math_tokens(text),
        "numbers": number_tokens(text),
        "units": unit_tokens(text),
        "citations": citation_tokens(text),
        "cross_references": cross_reference_tokens(text),
        "links": URL_OR_DOI.findall(text),
    }


def retained_counts(source_values: list[str], target_values: list[str]) -> tuple[int, int]:
    source_counts = Counter(source_values)
    target_counts = Counter(target_values)
    total = sum(source_counts.values())
    retained = sum(min(count, target_counts[value]) for value, count in source_counts.items())
    return retained, total


def confirmed_glossary(glossary: Any) -> list[dict[str, Any]]:
    terms: list[dict[str, Any]] = []
    for term in glossary.get("terms", []):
        if not isinstance(term, dict):
            continue
        status = str(term.get("status", "confirmed")).strip().lower()
        if (
            str(term.get("source", "")).strip()
            and str(term.get("target", "")).strip()
            and status not in {"candidate", "rejected", "unconfirmed"}
        ):
            terms.append(term)
    return terms


def analyze(
    label: str,
    source_document: Any,
    translation_document: Any,
    glossary: Any,
) -> dict[str, Any]:
    source_units = {
        str(unit["id"]): unit
        for unit in source_document.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    target_units = {
        str(unit["id"]): unit
        for unit in load_units(translation_document)
        if unit.get("id")
    }
    required = required_ids(source_document, translation_document)
    terms = confirmed_glossary(glossary)
    accounted = 0
    nonempty = 0
    basis_expected = 0
    basis_present = 0
    glossary_expected = 0
    glossary_satisfied = 0
    token_retained = 0
    token_total = 0
    token_breakdown: dict[str, dict[str, Any]] = {}

    for token_type in (
        "math",
        "numbers",
        "units",
        "citations",
        "cross_references",
        "links",
    ):
        token_breakdown[token_type] = {"retained": 0, "total": 0, "rate": 1.0}

    for unit_id in required:
        source_unit = source_units.get(unit_id, {})
        target_unit = target_units.get(unit_id, {})
        source_text = str(source_unit.get("text", ""))
        target_text = str(target_unit.get("translation", "")).strip()
        status = str(target_unit.get("status", "pending")).strip().lower()
        basis = str(target_unit.get("basis", "")).strip()
        if target_text or status in {"skip", "non_translatable"}:
            accounted += 1
        if target_text:
            nonempty += 1
        if status != "skip":
            basis_expected += 1
            if basis:
                basis_present += 1

        source_tokens = protected_tokens(source_text)
        target_tokens = protected_tokens(target_text)
        for token_type, source_values in source_tokens.items():
            retained, total = retained_counts(source_values, target_tokens[token_type])
            token_breakdown[token_type]["retained"] += retained
            token_breakdown[token_type]["total"] += total
            token_retained += retained
            token_total += total

        for term in terms:
            source_term = str(term.get("source", "")).strip()
            if not term_occurs(source_text, source_term):
                continue
            glossary_expected += 1
            accepted = [str(term.get("target", "")).strip()]
            aliases = term.get("accepted_targets", [])
            if isinstance(aliases, list):
                accepted.extend(str(alias).strip() for alias in aliases)
            if any(target_term_occurs(target_text, value) for value in accepted):
                glossary_satisfied += 1

    for token_type, item in token_breakdown.items():
        item["rate"] = round(item["retained"] / item["total"], 4) if item["total"] else 1.0

    required_count = len(required)
    return {
        "label": label,
        "required_units": required_count,
        "accounted_units": accounted,
        "nonempty_translation_units": nonempty,
        "accounted_coverage": round(accounted / required_count, 4) if required_count else 0.0,
        "nonempty_translation_coverage": (
            round(nonempty / required_count, 4) if required_count else 0.0
        ),
        "basis_coverage": (
            round(basis_present / basis_expected, 4) if basis_expected else 0.0
        ),
        "confirmed_glossary_terms": len(terms),
        "glossary_expected_unit_terms": glossary_expected,
        "glossary_satisfied_unit_terms": glossary_satisfied,
        "glossary_consistency_rate": (
            round(glossary_satisfied / glossary_expected, 4)
            if glossary_expected
            else 1.0
        ),
        "protected_tokens": {
            "retained": token_retained,
            "total": token_total,
            "rate": round(token_retained / token_total, 4) if token_total else 1.0,
            "by_type": token_breakdown,
        },
    }


def metric_delta(skill: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "accounted_coverage_delta": round(
            skill["accounted_coverage"] - baseline["accounted_coverage"], 4
        ),
        "nonempty_translation_coverage_delta": round(
            skill["nonempty_translation_coverage"]
            - baseline["nonempty_translation_coverage"],
            4,
        ),
        "glossary_consistency_rate_delta": round(
            skill["glossary_consistency_rate"] - baseline["glossary_consistency_rate"],
            4,
        ),
        "protected_token_retention_rate_delta": round(
            skill["protected_tokens"]["rate"] - baseline["protected_tokens"]["rate"], 4
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-blocks", default="/app/output/source-blocks.json")
    parser.add_argument("--translation", default="/app/output/translation.json")
    parser.add_argument("--glossary", default="/app/output/glossary.json")
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--baseline-translation", default=None)
    parser.add_argument("--baseline-label", default="baseline")
    parser.add_argument("--run-metadata", default=None)
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    source_path = Path(args.source_blocks)
    translation_path = Path(args.translation)
    glossary_path = Path(args.glossary)
    source_document = read_json(source_path)
    translation_document = read_json(translation_path)
    glossary = read_json(glossary_path) if glossary_path.exists() else {"terms": []}
    case = read_json(Path(args.case_json)) if Path(args.case_json).exists() else {}

    skill_metrics = analyze("skill", source_document, translation_document, glossary)
    baseline: dict[str, Any] | None = None
    comparison: dict[str, Any] = {
        "status": "not_measured",
        "reason": "No baseline translation was supplied; no gain value was inferred.",
    }
    if args.baseline_translation:
        baseline_path = Path(args.baseline_translation)
        baseline_document = read_json(baseline_path)
        baseline = analyze(
            args.baseline_label, source_document, baseline_document, glossary
        )
        comparison = {
            "status": "measured",
            "baseline_label": args.baseline_label,
            "baseline_file": str(baseline_path),
            "baseline_sha256": sha256_file(baseline_path),
            "source_sha256_match": (
                not baseline_document.get("source_sha256")
                or baseline_document.get("source_sha256")
                == source_document.get("source_sha256")
            ),
            "delta": metric_delta(skill_metrics, baseline),
        }

    run_metadata: dict[str, Any] = {
        "status": "not_measured",
        "reason": "No fair run metadata was supplied. Do not infer time or request savings.",
    }
    if args.run_metadata:
        metadata_path = Path(args.run_metadata)
        metadata = read_json(metadata_path)
        run_metadata = {
            "status": "supplied",
            "file": str(metadata_path),
            "sha256": sha256_file(metadata_path),
            "values": metadata,
        }

    report = {
        "schema_version": "translation-evidence-report/v1",
        "case_id": case.get("case_id") or source_document.get("case_id"),
        "source_path": source_document.get("source_path"),
        "source_sha256": source_document.get("source_sha256"),
        "translation_sha256": sha256_file(translation_path),
        "glossary_sha256": sha256_file(glossary_path) if glossary_path.exists() else None,
        "output_contract_fields": [
            str(field)
            for field in (
                find_contract(case).keys()
                if isinstance(find_contract(case), dict)
                else []
            )
        ],
        "skill_metrics": skill_metrics,
        "baseline_metrics": baseline,
        "comparison": comparison,
        "run_metadata": run_metadata,
        "notes": [
            "Metrics are computed from the supplied files; no benchmark score is inferred.",
            "Basis coverage measures traceable translation records, not translation quality by itself.",
            "Use the same source, glossary, model budget, and task instruction for a fair baseline comparison.",
        ],
    }
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "translation-evidence.json"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# Translation evidence report",
        "",
        f"- Case: `{report['case_id']}`",
        f"- Required units: {skill_metrics['required_units']}",
        f"- Accounted units: {skill_metrics['accounted_units']}",
        f"- Basis coverage: {skill_metrics['basis_coverage']}",
        f"- Glossary consistency: {skill_metrics['glossary_consistency_rate']}",
        f"- Protected-token retention: {skill_metrics['protected_tokens']['rate']}",
        "",
        "## Protected tokens",
        "",
        "| Type | Retained | Total | Rate |",
        "|---|---:|---:|---:|",
    ]
    for token_type, item in skill_metrics["protected_tokens"]["by_type"].items():
        lines.append(
            f"| {token_type} | {item['retained']} | {item['total']} | {item['rate']} |"
        )
    lines.extend(["", "## Fair comparison", ""])
    if comparison["status"] == "measured":
        for key, value in comparison["delta"].items():
            lines.append(f"- `{key}`: {value}")
    else:
        lines.append(comparison["reason"])
    lines.extend(
        [
            "",
            "No benchmark score, elapsed time, or request saving is inferred unless recorded in the supplied metadata.",
        ]
    )
    md_path = output_dir / "translation-evidence.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "success",
                "evidence_json": str(json_path),
                "evidence_markdown": str(md_path),
                "comparison_status": comparison["status"],
                "protected_token_retention": skill_metrics["protected_tokens"]["rate"],
                "glossary_consistency_rate": skill_metrics["glossary_consistency_rate"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
