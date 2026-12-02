#!/usr/bin/env python3
"""Run translation checks, assemble deliverables, and write result.json."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from continuity_state import write_state


def run_script(script: Path, args: list[str]) -> dict[str, Any]:
    process = subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    return {
        "script": script.name,
        "returncode": process.returncode,
        "stdout": process.stdout.strip(),
        "stderr": process.stderr.strip(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--translation", default=None)
    parser.add_argument("--glossary", default=None)
    parser.add_argument("--contract-results", default=None)
    parser.add_argument("--baseline-translation", default=None)
    parser.add_argument("--baseline-label", default="baseline")
    parser.add_argument("--run-metadata", default=None)
    parser.add_argument("--summary", default=None)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument(
        "--checkpoint",
        action="store_true",
        help=(
            "Mid-run safety delivery: keep going when a gate fails, and succeed as "
            "long as a parseable result.json was written. Use it after the first "
            "merged batch so the case always ships an honest partial result."
        ),
    )
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    translation = args.translation or str(output_dir / "translation.json")
    glossary = args.glossary or str(output_dir / "glossary.json")
    contract_results = args.contract_results or str(output_dir / "contract-results.json")
    summary = args.summary

    steps: list[dict[str, Any]] = []
    check_args = [
        "--source-blocks",
        str(output_dir / "source-blocks.json"),
        "--translation",
        translation,
        "--glossary",
        glossary,
        "--output-dir",
        str(output_dir),
    ]
    if args.strict:
        check_args.append("--strict")
    steps.append(run_script(script_dir / "check_translation.py", check_args))

    if not summary:
        check_path = output_dir / "translation-check.json"
        check = (
            json.loads(check_path.read_text(encoding="utf-8"))
            if check_path.exists()
            else {}
        )
        metrics = check.get("metrics", {}) if isinstance(check, dict) else {}
        acceptance = check.get("acceptance", {}) if isinstance(check, dict) else {}
        summary = (
            "Source-grounded scholarly translation; "
            f"accounted {check.get('translated_unit_count', 0)}/"
            f"{check.get('source_unit_count', 0)} units; "
            f"basis coverage {metrics.get('basis_coverage', 0.0)}; "
            f"glossary consistency {metrics.get('glossary_consistency_rate', 1.0)}; "
            f"protected-token preservation {acceptance.get('protected_tokens_preserved', False)}."
        )

    steps.append(
        run_script(
            script_dir / "assemble_deliverable.py",
            [
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                translation,
                "--case-json",
                args.case_json,
                "--output-dir",
                str(output_dir),
                "--glossary",
                glossary,
            ],
        )
    )

    evidence_args = [
        "--source-blocks",
        str(output_dir / "source-blocks.json"),
        "--translation",
        translation,
        "--glossary",
        glossary,
        "--case-json",
        args.case_json,
        "--output-dir",
        str(output_dir),
    ]
    if args.baseline_translation:
        evidence_args.extend(
            [
                "--baseline-translation",
                args.baseline_translation,
                "--baseline-label",
                args.baseline_label,
            ]
        )
    if args.run_metadata:
        evidence_args.extend(["--run-metadata", args.run_metadata])
    steps.append(
        run_script(script_dir / "build_evidence_report.py", evidence_args)
    )

    write_args = [
        "--case-json",
        args.case_json,
        "--output-dir",
        str(output_dir),
        "--summary",
        summary,
    ]
    if Path(contract_results).exists():
        write_args.extend(["--contract-results", contract_results])
    steps.append(run_script(script_dir / "write_result.py", write_args))

    steps.append(
        run_script(
            script_dir / "check_delivery.py",
            [
                "--case-json",
                args.case_json,
                "--output-dir",
                str(output_dir),
            ],
        )
    )

    inferred_batch_dir = output_dir.parent / "work" / "translation-batches"
    try:
        state = write_state(
            output_dir,
            inferred_batch_dir if inferred_batch_dir.exists() else None,
        )
        steps.append(
            {
                "script": "continuity_state.py",
                "returncode": 0,
                "stdout": json.dumps(
                    {"phase": state.get("phase"), "revision": state.get("revision")}
                ),
                "stderr": "",
            }
        )
    except Exception as exc:  # Keep the finalizer diagnostic instead of hiding a state failure.
        steps.append(
            {
                "script": "continuity_state.py",
                "returncode": 1,
                "stdout": "",
                "stderr": f"{type(exc).__name__}: {exc}",
            }
        )

    result_path = output_dir / "result.json"
    result_status = None
    contract_status = None
    if result_path.exists():
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
            result_status = result.get("status")
            contract_status = result.get("contract_validation", {}).get("status")
        except (OSError, json.JSONDecodeError):
            pass
    report = {
        "schema_version": "translation-finalize/v1",
        "status": "success"
        if all(step["returncode"] == 0 for step in steps)
        else "partial_or_failed",
        "checkpoint": bool(args.checkpoint),
        "result_status": result_status,
        "contract_status": contract_status,
        "steps": steps,
        "result": str(result_path),
    }
    (output_dir / "finalize-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.checkpoint:
        # A checkpoint exists so an incomplete run still ships a real result.
        if not result_path.exists():
            return 1
        return 0
    return 0 if all(step["returncode"] == 0 for step in steps) else 1


if __name__ == "__main__":
    raise SystemExit(main())
