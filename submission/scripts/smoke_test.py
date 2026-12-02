#!/usr/bin/env python3
"""Run deterministic end-to-end and negative checks for the translation Skill."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from check_translation import URL_OR_DOI


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
EXAMPLES = ROOT / "examples"


def run(command: list[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    process = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    if process.returncode != expected:
        raise AssertionError(
            "Unexpected exit code "
            f"{process.returncode}, expected {expected}\n"
            f"command: {command}\nstdout:\n{process.stdout}\nstderr:\n{process.stderr}"
        )
    return process


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    checks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="translation-skill-smoke-") as temporary:
        temp = Path(temporary)
        input_dir = temp / "input"
        output_dir = temp / "output"
        work_dir = temp / "work"
        batch_dir = work_dir / "translation-batches"
        input_dir.mkdir()
        output_dir.mkdir()
        work_dir.mkdir()
        shutil.copy2(EXAMPLES / "mini-paper.txt", input_dir / "paper.txt")
        shutil.copy2(EXAMPLES / "illustrative-case.json", input_dir / "case.json")
        (input_dir / "task.md").write_text(
            "Translate the supplied paper into Chinese and return the case output contract fields.\n",
            encoding="utf-8",
        )

        run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_case.py"),
                "--case",
                str(input_dir / "case.json"),
                "--input-root",
                str(input_dir),
                "--task",
                str(input_dir / "task.md"),
                "--output-dir",
                str(output_dir),
                "--work-dir",
                str(work_dir),
            ]
        )
        source_blocks = read_json(output_dir / "source-blocks.json")
        preparation = read_json(output_dir / "preparation.json")
        assert source_blocks["unit_count"] == 6, source_blocks
        assert preparation["required_contract_fields"] == [
            "translation_summary",
            "terminology_decisions",
        ], preparation
        source_audit = read_json(output_dir / "source-audit.json")
        assert source_audit["unit_count"] == 6, source_audit
        assert source_audit["page_count"] == 1, source_audit
        prepared_state = read_json(output_dir / "job-state.json")
        assert prepared_state["phase"] == "prepared", prepared_state
        assert prepared_state["progress"]["pending_units"] == 6, prepared_state
        assert prepared_state["invalidation"]["source_drift"] is False, prepared_state
        assert "init_translation.py" in prepared_state["next_action"]["command"], prepared_state
        assert (output_dir / "resume-brief.md").stat().st_size > 0
        checks.append("case preparation extracted six units and discovered the output contract")

        run(
            [
                sys.executable,
                str(SCRIPTS / "init_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--output-dir",
                str(output_dir),
            ]
        )
        template = read_json(output_dir / "translation.json")
        assert all("basis" in unit and "kind" in unit for unit in template["units"])
        assert (output_dir / "glossary.json").exists()
        checks.append("translation workspace initialized with kind and per-unit basis fields")

        run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_batches.py"),
                "--translation",
                str(output_dir / "translation.json"),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(batch_dir),
                "--max-units",
                "2",
            ]
        )
        manifest = read_json(batch_dir / "manifest.json")
        assert manifest["batch_count"] == 3, manifest
        batch_one = read_json(Path(manifest["batches"][0]))
        assert "context_after" in batch_one and "context_before" in batch_one, batch_one
        checks.append("long-document batching carries surrounding context")

        shutil.copy2(
            EXAMPLES / "illustrative-translation.json",
            output_dir / "translation.json",
        )
        shutil.copy2(
            EXAMPLES / "illustrative-glossary.json",
            output_dir / "glossary.json",
        )
        shutil.copy2(
            EXAMPLES / "illustrative-contract-results.json",
            output_dir / "contract-results.json",
        )
        run(
            [
                sys.executable,
                str(SCRIPTS / "finalize_case.py"),
                "--case-json",
                str(input_dir / "case.json"),
                "--output-dir",
                str(output_dir),
            ]
        )
        check = read_json(output_dir / "translation-check.json")
        delivery = read_json(output_dir / "delivery-check.json")
        result = read_json(output_dir / "result.json")
        assert check["coverage"] == 1.0, check
        assert check["metrics"]["basis_coverage"] == 1.0, check
        assert check["metrics"]["glossary_consistency_rate"] == 1.0, check
        assert delivery["status"] == "success", delivery
        assert result["status"] == "success", result
        assert result["translation_summary"], result
        assert result["terminology_decisions"], result
        assert (output_dir / "glossary.md").stat().st_size > 0
        completed_state = read_json(output_dir / "job-state.json")
        assert completed_state["phase"] == "complete", completed_state
        assert completed_state["progress"]["complete"] is True, completed_state
        assert completed_state["evidence"]["translation_check"][
            "valid_for_current_work"
        ] is True, completed_state
        assert completed_state["evidence"]["delivery_check"][
            "valid_for_current_work"
        ] is True, completed_state
        assert result["artifacts"]["continuity_state"] == "job-state.json", result
        assert result["artifacts"]["resume_brief"] == "resume-brief.md", result
        assert "Phase: `complete`" in (output_dir / "resume-brief.md").read_text(
            encoding="utf-8"
        )
        checks.append("end-to-end package passes quality, contract, and delivery gates")

        stale_dir = temp / "continuity-stale"
        shutil.copytree(output_dir, stale_dir)
        stale_translation = read_json(stale_dir / "translation.json")
        stale_translation["units"][1]["translation"] += " Revised after validation."
        write_json(stale_dir / "translation.json", stale_translation)
        run(
            [
                sys.executable,
                str(SCRIPTS / "continuity_state.py"),
                "--output-dir",
                str(stale_dir),
                "--quiet",
            ]
        )
        stale_state = read_json(stale_dir / "job-state.json")
        assert stale_state["phase"] != "complete", stale_state
        assert "translation-check" in stale_state["evidence"]["stale_evidence"], stale_state
        assert "delivery-check" in stale_state["evidence"]["stale_evidence"], stale_state
        checks.append("editing a validated translation invalidates old quality and delivery evidence")

        drift_dir = temp / "continuity-source-drift"
        shutil.copytree(output_dir, drift_dir)
        drifted_source = read_json(drift_dir / "source-blocks.json")
        drifted_source["source_sha256"] = "source-changed-after-review"
        write_json(drift_dir / "source-blocks.json", drifted_source)
        run(
            [
                sys.executable,
                str(SCRIPTS / "continuity_state.py"),
                "--output-dir",
                str(drift_dir),
                "--quiet",
            ]
        )
        drift_state = read_json(drift_dir / "job-state.json")
        assert drift_state["phase"] == "stale_source", drift_state
        assert drift_state["invalidation"]["source_drift"] is True, drift_state
        checks.append("a changed source identity blocks reuse of old translation evidence")

        bad_translation = read_json(EXAMPLES / "illustrative-translation.json")
        bad_translation["units"][1]["translation"] = bad_translation["units"][1][
            "translation"
        ].replace(" [12]", "")
        bad_path = output_dir / "translation-bad-citation.json"
        write_json(bad_path, bad_translation)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(bad_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        bad_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "citation_not_preserved"
            for issue in bad_report["issues"]
        ), bad_report
        checks.append("negative check detected a removed citation")

        bad_number = read_json(EXAMPLES / "illustrative-translation.json")
        bad_number["units"][2]["translation"] = bad_number["units"][2][
            "translation"
        ].replace("75%", "约七成五")
        number_path = output_dir / "translation-bad-number.json"
        write_json(number_path, bad_number)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(number_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        number_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "number_not_preserved"
            for issue in number_report["issues"]
        ), number_report
        checks.append("negative check detected a changed numeric value")

        added_number = read_json(EXAMPLES / "illustrative-translation.json")
        added_number["units"][2]["translation"] = added_number["units"][2][
            "translation"
        ].replace("（表 2）。", "（表 2，共 99 篇）。")
        added_number_path = output_dir / "translation-added-number.json"
        write_json(added_number_path, added_number)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(added_number_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ]
        )
        added_number_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "number_added"
            for issue in added_number_report["issues"]
        ), added_number_report
        checks.append("semantic-risk check flagged a numeric value absent from the source")

        long_source = " ".join(
            [
                "Accurate scientific translation requires the translator to preserve",
                "sentence boundaries, referential links, negation scope, hedging strength,",
                "quantified conditions, numerical values, units, citations, table labels,",
                "figure panels, equations, and the precise direction of causal and",
                "concessive relations. A compressed summary may appear fluent while",
                "omitting qualifications that change the interpretation. The reviewer",
                "should therefore compare every target sentence with the corresponding",
                "source sentence, restore omitted evidence, and record any unresolved",
                "ambiguity before the translation package is released.",
            ]
        )
        summary_source = read_json(output_dir / "source-blocks.json")
        summary_source["units"][1]["text"] = long_source
        summary_source["units"][1]["char_count"] = len(long_source)
        summary_source_path = output_dir / "source-blocks-summary-test.json"
        write_json(summary_source_path, summary_source)
        summary_translation = read_json(EXAMPLES / "illustrative-translation.json")
        summary_translation["units"][1]["source"] = long_source
        summary_translation["units"][1]["translation"] = "该研究强调翻译应准确。"
        summary_translation["units"][1]["basis"] = "Negative test for summary substitution."
        summary_path = output_dir / "translation-summary-substitution.json"
        write_json(summary_path, summary_translation)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(summary_source_path),
                "--translation",
                str(summary_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        summary_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "summary_substitution_risk"
            for issue in summary_report["issues"]
        ), summary_report
        checks.append("semantic-risk check rejected a long paragraph replaced by a summary")

        table_caption_source = read_json(output_dir / "source-blocks.json")
        table_caption_source["units"][1]["kind"] = "table"
        table_caption_source["units"][1]["text"] = (
            "| Dose | Response |\n"
            "|---|---|\n"
            "| 5 mg | 12% |\n"
            "| 10 mg | 24% |"
        )
        table_caption_source["units"][1]["char_count"] = len(
            table_caption_source["units"][1]["text"]
        )
        table_caption_source["units"][2]["kind"] = "caption"
        table_caption_source["units"][2]["text"] = (
            "Figure 1. (A) Control response. (B) Treated response."
        )
        table_caption_source["units"][2]["char_count"] = len(
            table_caption_source["units"][2]["text"]
        )
        table_caption_source_path = output_dir / "source-blocks-table-caption-test.json"
        write_json(table_caption_source_path, table_caption_source)
        table_caption_translation = read_json(EXAMPLES / "illustrative-translation.json")
        table_caption_translation["units"][1]["source"] = table_caption_source[
            "units"
        ][1]["text"]
        table_caption_translation["units"][1]["translation"] = (
            "A 组使用 5 mg 剂量，反应率为 12%；B 组使用 10 mg 剂量，反应率为 24%。"
        )
        table_caption_translation["units"][1]["basis"] = (
            "Negative test: all values retained but the table was flattened."
        )
        table_caption_translation["units"][2]["source"] = table_caption_source[
            "units"
        ][2]["text"]
        table_caption_translation["units"][2]["translation"] = "图1。（A）对照响应。"
        table_caption_translation["units"][2]["basis"] = (
            "Negative test: figure number and panel A retained, panel B omitted."
        )
        table_caption_translation_path = output_dir / "translation-table-caption-test.json"
        write_json(table_caption_translation_path, table_caption_translation)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(table_caption_source_path),
                "--translation",
                str(table_caption_translation_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ]
        )
        table_caption_report = read_json(output_dir / "translation-check.json")
        table_caption_codes = {
            issue["code"] for issue in table_caption_report["issues"]
        }
        assert "table_structure_changed" in table_caption_codes, table_caption_report
        assert "caption_panel_missing" in table_caption_codes, table_caption_report
        checks.append("semantic-risk check flagged table flattening and a lost caption panel")

        no_basis = read_json(EXAMPLES / "illustrative-translation.json")
        no_basis["units"][0]["basis"] = ""
        no_basis_path = output_dir / "translation-no-basis.json"
        write_json(no_basis_path, no_basis)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(no_basis_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        basis_report = read_json(output_dir / "translation-check.json")
        assert any(issue["code"] == "basis_missing" for issue in basis_report["issues"])
        checks.append("negative check detected a missing translation basis")

        source_preserved = read_json(EXAMPLES / "illustrative-translation.json")
        for unit in source_preserved["units"]:
            unit["translation"] = unit["source"]
            unit["status"] = "preserved"
            unit["basis"] = "Source-preservation negative test."
        preserved_path = output_dir / "translation-source-preserved.json"
        write_json(preserved_path, source_preserved)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(preserved_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        language_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "target_language_missing"
            for issue in language_report["issues"]
        ), language_report
        checks.append("negative check rejected source-preserved prose in a Chinese task")

        untranslated = read_json(EXAMPLES / "illustrative-translation.json")
        for unit in untranslated["units"]:
            unit["translation"] = ""
            unit["status"] = "non_translatable"
            unit["basis"] = "Negative test attempting to bypass translation."
        untranslated_path = output_dir / "translation-untranslated.json"
        write_json(untranslated_path, untranslated)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(untranslated_path),
                "--glossary",
                str(output_dir / "glossary.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        untranslated_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "empty_translation"
            for issue in untranslated_report["issues"]
        ), untranslated_report
        checks.append("negative check rejected empty non_translatable units")

        bad_result = read_json(output_dir / "result.json")
        bad_result.pop("translation_summary", None)
        bad_result_path = output_dir / "result-missing-contract.json"
        write_json(bad_result_path, bad_result)
        shutil.copy2(bad_result_path, output_dir / "result.json")
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_delivery.py"),
                "--case-json",
                str(input_dir / "case.json"),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        bad_delivery = read_json(output_dir / "delivery-check.json")
        assert any(
            issue["code"] == "contract_field_missing"
            for issue in bad_delivery["issues"]
        ), bad_delivery
        checks.append("negative check rejected a missing contract field")

        candidate_glossary = read_json(EXAMPLES / "illustrative-glossary.json")
        for term in candidate_glossary.get("terms", []):
            term["status"] = "candidate"
        candidate_glossary_path = output_dir / "glossary-candidates-only.json"
        write_json(candidate_glossary_path, candidate_glossary)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(output_dir / "source-blocks.json"),
                "--translation",
                str(EXAMPLES / "illustrative-translation.json"),
                "--glossary",
                str(candidate_glossary_path),
                "--output-dir",
                str(output_dir),
            ],
            expected=1,
        )
        candidate_report = read_json(output_dir / "translation-check.json")
        assert any(
            issue["code"] == "glossary_not_confirmed"
            for issue in candidate_report["issues"]
        ), candidate_report
        checks.append("candidate-only terminology cannot claim successful completion")

        batch_output = temp / "batch-output"
        batch_work = temp / "batch-work"
        batch_output.mkdir()
        batch_work.mkdir()
        shutil.copy2(output_dir / "source-blocks.json", batch_output / "source-blocks.json")
        run(
            [
                sys.executable,
                str(SCRIPTS / "init_translation.py"),
                "--source-blocks",
                str(batch_output / "source-blocks.json"),
                "--output-dir",
                str(batch_output),
            ]
        )
        run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_batches.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--glossary",
                str(batch_output / "glossary.json"),
                "--output-dir",
                str(batch_work / "translation-batches"),
                "--max-units",
                "2",
            ]
        )
        batch_manifest = read_json(batch_work / "translation-batches" / "manifest.json")
        assert batch_manifest["status"] == "ready", batch_manifest
        assert batch_manifest["max_units_per_batch"] == 2, batch_manifest
        assert len(batch_manifest["batches"]) == 3, batch_manifest
        assert len(batch_manifest["response_templates"]) == 3, batch_manifest
        assert all(Path(path).exists() for path in batch_manifest["response_templates"])
        first_batch = read_json(Path(batch_manifest["batches"][0]))
        first_response = read_json(Path(batch_manifest["response_templates"][0]))
        assert first_batch["response_template"] == Path(batch_manifest["response_templates"][0]).name
        assert set(first_response["units"][0]) == {"id", "translation", "notes", "basis"}
        assert first_response["review"] == {
            "completed": False,
            "checks": [],
            "findings": [],
        }
        assert "quality_focus" in first_batch["units"][0]
        assert first_batch["instructions"][0].startswith("This batch file is read-only")

        batch_translation = read_json(batch_output / "translation.json")
        source_by_id = {unit["id"]: unit["source"] for unit in batch_translation["units"]}
        status_before = run(
            [
                sys.executable,
                str(SCRIPTS / "translation_status.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--batch-dir",
                str(batch_work / "translation-batches"),
                "--output-dir",
                str(batch_output),
            ],
            expected=1,
        )
        initial_progress = json.loads(status_before.stdout)
        assert initial_progress["pending_units"] == 6, initial_progress
        assert initial_progress["next_action"].endswith("batch-001.response.json.")

        for response_file in batch_manifest["response_templates"]:
            response_path = Path(response_file)
            response = read_json(response_path)
            for unit in response["units"]:
                unit["translation"] = source_by_id[unit["id"]]
                unit["basis"] = "Compact response plumbing test; status intentionally omitted."
            response["review"] = {
                "completed": True,
                "checks": [
                    "sentence_boundaries",
                    "referents",
                    "negation_scope",
                    "logical_relations",
                    "hedging_quantifiers",
                    "terminology_and_protected_evidence",
                ],
                "findings": [],
            }
            write_json(response_path, response)

        protected_rerun = run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_batches.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--glossary",
                str(batch_output / "glossary.json"),
                "--output-dir",
                str(batch_work / "translation-batches"),
            ],
            expected=1,
        )
        assert "Existing response templates contain work" in protected_rerun.stderr

        status_after = run(
            [
                sys.executable,
                str(SCRIPTS / "translation_status.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--batch-dir",
                str(batch_work / "translation-batches"),
                "--output-dir",
                str(batch_output),
            ],
            expected=1,
        )
        final_progress = json.loads(status_after.stdout)
        assert final_progress["status"] == "incomplete", final_progress
        assert final_progress["pending_units"] == 6, final_progress
        assert final_progress["response_templates"]["complete_response_batch_count"] == 3
        assert "Merge the completed response template(s)" in final_progress["next_action"]

        merge_output = run(
            [
                sys.executable,
                str(SCRIPTS / "merge_batches.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--batch-dir",
                str(batch_work / "translation-batches"),
                "--strict",
            ]
        )
        merge_report = json.loads(merge_output.stdout)
        assert merge_report["response_mode"] == "compact", merge_report
        assert merge_report["merged_units"] == 6, merge_report
        merged = read_json(batch_output / "translation.json")
        assert all(unit["status"] == "translated" for unit in merged["units"])
        assert len(merged["semantic_reviews"]) == 3

        status_after_merge = run(
            [
                sys.executable,
                str(SCRIPTS / "translation_status.py"),
                "--translation",
                str(batch_output / "translation.json"),
                "--batch-dir",
                str(batch_work / "translation-batches"),
                "--output-dir",
                str(batch_output),
            ]
        )
        completed_progress = json.loads(status_after_merge.stdout)
        assert completed_progress["status"] == "complete", completed_progress
        assert completed_progress["complete_units"] == 6, completed_progress
        checks.append("compact response templates merge by ID and default omitted status to translated")

        ocr_input = temp / "ocr-input"
        ocr_output = temp / "ocr-output"
        ocr_work = temp / "ocr-work"
        ocr_pages = ocr_work / "ocr-pages"
        ocr_input.mkdir()
        ocr_output.mkdir()
        ocr_pages.mkdir(parents=True)
        shutil.copy2(EXAMPLES / "mini-paper.txt", ocr_input / "paper.txt")
        shutil.copy2(EXAMPLES / "illustrative-case.json", ocr_input / "case.json")
        (ocr_input / "task.md").write_text(
            "Translate the supplied paper into Chinese.\n",
            encoding="utf-8",
        )
        (ocr_pages / "page-001.txt").write_text(
            "Abstract\n\nA grounded translation preserves terminology and evidence [12].\n",
            encoding="utf-8",
        )
        (ocr_pages / "page-003.txt").write_text(
            "Results\n\nThe measured value was 75% in 24 samples.\n",
            encoding="utf-8",
        )
        run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_case.py"),
                "--case",
                str(ocr_input / "case.json"),
                "--input-root",
                str(ocr_input),
                "--task",
                str(ocr_input / "task.md"),
                "--output-dir",
                str(ocr_output),
                "--work-dir",
                str(ocr_work),
                "--ocr-dir",
                str(ocr_pages),
            ]
        )
        ocr_blocks = read_json(ocr_output / "source-blocks.json")
        ocr_audit = read_json(ocr_output / "source-audit.json")
        assert ocr_blocks["extraction_method"] == "platform-ocr-page-text", ocr_blocks
        assert ocr_blocks["page_count"] == 3, ocr_blocks
        assert {unit["page"] for unit in ocr_blocks["units"]} == {1, 3}, ocr_blocks
        assert ocr_blocks["units"][0]["id"] == "p001-b001", ocr_blocks
        assert ocr_audit["visual_review_queue"] == [
            {"page": 2, "reasons": ["no_extractable_text"]}
        ], ocr_audit
        checks.append("OCR page text enters the same page-aware unit and audit pipeline")

        auto_source_path = temp / "auto-source.json"
        auto_output = temp / "auto-output"
        auto_output.mkdir()
        write_json(
            auto_source_path,
            {
                "schema_version": "source-blocks/v1",
                "case_id": "auto-preserve-test",
                "target_language": "zh-CN",
                "units": [
                    {"id": "p001-b001", "page": 1, "kind": "heading", "source_ref": "p.1 block 1", "text": "References"},
                    {"id": "p001-b002", "page": 1, "kind": "body", "source_ref": "p.1 block 2", "text": "Smith J. 2024. Example title. Journal 12:34-56. doi:10.1000/example"},
                    {"id": "p001-b003", "page": 1, "kind": "heading", "source_ref": "p.1 block 3", "text": "Appendix"},
                    {"id": "p001-b004", "page": 1, "kind": "equation", "source_ref": "p.1 block 4", "text": "$$E=mc^2$$"},
                    {"id": "p001-b005", "page": 1, "kind": "body", "source_ref": "p.1 block 5", "text": "Appendix discussion remains pending."},
                ],
            },
        )
        run(
            [
                sys.executable,
                str(SCRIPTS / "init_translation.py"),
                "--source-blocks",
                str(auto_source_path),
                "--output-dir",
                str(auto_output),
            ]
        )
        auto_translation = read_json(auto_output / "translation.json")
        auto_statuses = [unit["status"] for unit in auto_translation["units"]]
        assert auto_statuses == ["pending", "preserved", "pending", "preserved", "pending"], auto_statuses
        assert auto_translation["units"][1]["basis"]
        assert auto_translation["units"][3]["basis"]
        auto_glossary = read_json(auto_output / "glossary.json")
        auto_glossary["terms"] = [
            {
                "source": "Journal",
                "target": "期刊",
                "status": "confirmed",
                "count": 1,
            }
        ]
        write_json(auto_output / "glossary.json", auto_glossary)
        run(
            [
                sys.executable,
                str(SCRIPTS / "check_translation.py"),
                "--source-blocks",
                str(auto_source_path),
                "--translation",
                str(auto_output / "translation.json"),
                "--glossary",
                str(auto_output / "glossary.json"),
                "--output-dir",
                str(auto_output),
            ],
            expected=1,
        )
        auto_report = read_json(auto_output / "translation-check.json")
        assert not any(
            issue["code"] == "glossary_term_missing"
            for issue in auto_report["issues"]
        ), auto_report
        checks.append("reference entries and pure equations are preserved without a model request")

        illustrative_result = read_json(EXAMPLES / "illustrative-result.json")
        assert illustrative_result["illustrative_notice"].startswith("Synthetic")
        assert illustrative_result["case_id"] == "illustrative-translation-example"
        assert illustrative_result["status"] == "success"
        checks.append("illustrative result is valid and explicitly marked synthetic")

        link_samples = {
            "https://doi.org/10.1000/example.": ["https://doi.org/10.1000/example"],
            "doi:10.1000/example；": ["doi:10.1000/example"],
            "https://example.org/path": ["https://example.org/path"],
        }
        for text, expected_links in link_samples.items():
            assert URL_OR_DOI.findall(text) == expected_links, (text, URL_OR_DOI.findall(text))
        checks.append("link extraction excludes sentence punctuation without changing the URL")

        planner_dir = temp / "planner"
        planner_dir.mkdir()
        long_units = []
        for index in range(200):
            page = (index // 20) + 1
            long_units.append(
                {
                    "id": f"p{page:03d}-b{(index % 20) + 1:03d}",
                    "page": page,
                    "kind": "body",
                    "source_ref": f"p{page}-b{(index % 20) + 1}",
                    "source": "A representative scientific sentence for batching. " * 4,
                    "translation": "",
                    "status": "pending",
                    "notes": "",
                    "basis": "",
                }
            )
        write_json(
            planner_dir / "translation.json",
            {
                "case_id": "planner-check",
                "target_language": "zh-CN",
                "scope": {"mode": "full"},
                "units": long_units,
            },
        )
        write_json(planner_dir / "glossary.json", {"terms": []})
        run(
            [
                sys.executable,
                str(SCRIPTS / "prepare_batches.py"),
                "--translation",
                str(planner_dir / "translation.json"),
                "--glossary",
                str(planner_dir / "glossary.json"),
                "--output-dir",
                str(planner_dir / "batches"),
            ]
        )
        plan_manifest = read_json(planner_dir / "batches" / "manifest.json")
        plan = plan_manifest["budget_plan"]
        assert plan["reason"] == "largest_safe_batch", plan
        assert plan["max_units_per_batch"] == 24, plan
        assert plan_manifest["batch_count"] == 9, plan_manifest["batch_count"]
        assert plan["within_budget"] is True, plan
        assert plan["projected_requests"] <= plan["request_budget"], plan
        checks.append("request-budget planner fits a 200-unit paper inside 64 model requests")

        checkpoint_dir = temp / "checkpoint"
        checkpoint_dir.mkdir()
        shutil.copy2(output_dir / "source-blocks.json", checkpoint_dir / "source-blocks.json")
        shutil.copy2(output_dir / "glossary.json", checkpoint_dir / "glossary.json")
        shutil.copy2(input_dir / "case.json", checkpoint_dir / "case.json")
        partial_translation = read_json(output_dir / "translation.json")
        for unit in partial_translation["units"][1:]:
            unit["translation"] = ""
            unit["status"] = "pending"
            unit["basis"] = ""
        write_json(checkpoint_dir / "translation.json", partial_translation)
        run(
            [
                sys.executable,
                str(SCRIPTS / "finalize_case.py"),
                "--case-json",
                str(checkpoint_dir / "case.json"),
                "--output-dir",
                str(checkpoint_dir),
                "--checkpoint",
            ]
        )
        checkpoint_result = read_json(checkpoint_dir / "result.json")
        assert checkpoint_result["status"] == "partial", checkpoint_result["status"]
        assert checkpoint_result["case_id"], checkpoint_result
        assert read_json(checkpoint_dir / "finalize-report.json")["checkpoint"] is True
        checks.append("mid-run checkpoint ships an honest partial result instead of nothing")

        benchmark_output = temp / "benchmark-evidence.json"
        run(
            [
                sys.executable,
                str(SCRIPTS / "run_benchmark.py"),
                "--root",
                str(ROOT / "benchmarks"),
                "--out",
                str(benchmark_output),
            ]
        )
        benchmark = read_json(benchmark_output)
        assert benchmark["status"] == "success", benchmark
        assert benchmark["aggregate"]["case_count"] == 3, benchmark
        assert benchmark["aggregate"]["skill_glossary_consistency_rate"] == 1.0, benchmark
        assert benchmark["aggregate"]["skill_protected_token_retention_rate"] == 1.0, benchmark
        checks.append("authored regression benchmark passes all three failure-mode cases")

    run(
        [sys.executable, str(SCRIPTS / "check_bundle.py"), "--root", str(ROOT)]
    )
    checks.append("submission bundle satisfies file, encoding, size, and symlink limits")

    print("PASS")
    for check in checks:
        print(f"- {check}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
