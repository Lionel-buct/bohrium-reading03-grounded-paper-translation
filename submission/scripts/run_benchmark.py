#!/usr/bin/env python3
"""Run authored failure-mode translation benchmarks and emit measured results."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from build_evidence_report import analyze, metric_delta


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def average(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="benchmarks")
    parser.add_argument("--out", default="benchmark-evidence.json")
    args = parser.parse_args()

    root = Path(args.root)
    manifest = read_json(root / "manifest.json")
    cases: list[dict[str, Any]] = []
    failures: list[str] = []

    for entry in manifest.get("cases", []):
        if not isinstance(entry, dict) or not entry.get("id"):
            failures.append("manifest contains a case without an id")
            continue
        case_id = str(entry["id"])
        case_dir = root / case_id
        source = read_json(case_dir / "source-blocks.json")
        glossary = read_json(case_dir / "glossary.json")
        baseline_document = read_json(case_dir / "baseline.json")
        skill_document = read_json(case_dir / "skill.json")

        if baseline_document.get("source_sha256") != source.get("source_sha256"):
            failures.append(f"{case_id}: baseline source hash mismatch")
        if skill_document.get("source_sha256") != source.get("source_sha256"):
            failures.append(f"{case_id}: skill source hash mismatch")

        baseline = analyze("baseline", source, baseline_document, glossary)
        skill = analyze("skill", source, skill_document, glossary)
        delta = metric_delta(skill, baseline)
        expected = entry.get("expected", {}) if isinstance(entry.get("expected"), dict) else {}
        requirements = {
            "skill_glossary_consistency_rate": skill["glossary_consistency_rate"],
            "skill_protected_token_retention_rate": skill["protected_tokens"]["rate"],
            "minimum_glossary_delta": delta["glossary_consistency_rate_delta"],
            "minimum_protected_token_delta": delta["protected_token_retention_rate_delta"],
        }
        checks: list[dict[str, Any]] = []
        for name, expected_value in expected.items():
            observed = requirements.get(name)
            passed = observed is not None and float(observed) >= float(expected_value)
            checks.append(
                {
                    "name": name,
                    "expected_at_least": expected_value,
                    "observed": observed,
                    "status": "pass" if passed else "fail",
                }
            )
            if not passed:
                failures.append(f"{case_id}: {name} expected >= {expected_value}, observed {observed}")

        cases.append(
            {
                "case_id": case_id,
                "title": entry.get("title"),
                "failure_focus": entry.get("failure_focus", []),
                "manual_review": entry.get("manual_review", {}),
                "baseline_metrics": baseline,
                "skill_metrics": skill,
                "delta": delta,
                "acceptance": checks,
            }
        )

    aggregate = {
        "case_count": len(cases),
        "baseline_glossary_consistency_rate": average(
            [float(case["baseline_metrics"]["glossary_consistency_rate"]) for case in cases]
        ),
        "skill_glossary_consistency_rate": average(
            [float(case["skill_metrics"]["glossary_consistency_rate"]) for case in cases]
        ),
        "baseline_protected_token_retention_rate": average(
            [float(case["baseline_metrics"]["protected_tokens"]["rate"]) for case in cases]
        ),
        "skill_protected_token_retention_rate": average(
            [float(case["skill_metrics"]["protected_tokens"]["rate"]) for case in cases]
        ),
    }
    report = {
        "schema_version": "translation-benchmark-evidence/v1",
        "status": "success" if not failures else "failed",
        "scope": manifest.get("description"),
        "method": "Deterministic comparison of authored failure-mode control translations with source-grounded corrected translations using the same source, glossary, unit IDs, and metric code as production checks.",
        "limitations": [
            "The baseline files are authored controls for regression testing, not outputs from a model run.",
            "The benchmark demonstrates enforced safeguards and measurable deltas on the included fixtures.",
            "It is not a hidden-case result, an official platform score, or a time-saving claim."
        ],
        "aggregate": aggregate,
        "cases": cases,
        "failures": failures,
    }

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": report["status"],
                "cases": len(cases),
                "aggregate": aggregate,
                "failures": failures,
                "output": str(target),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
