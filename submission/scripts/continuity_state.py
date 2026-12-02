#!/usr/bin/env python3
"""Persist a resumable translation state and invalidate stale evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "translation-continuity/v1"
FINAL_UNIT_STATUSES = {"translated", "preserved", "non_translatable"}
CONTINUITY_ORIGIN = (
    "Adapted from Continuity v3.9.4 (MIT): persistent handoff, stop points, "
    "evidence freshness, and source-change invalidation."
)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def stable_hash(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def translation_content_fingerprint(translation: Any) -> str:
    if not isinstance(translation, dict):
        return stable_hash({})
    units = []
    for unit in translation.get("units", []):
        if not isinstance(unit, dict):
            continue
        units.append(
            {
                "id": unit.get("id"),
                "status": unit.get("status"),
                "translation": unit.get("translation", ""),
                "notes": unit.get("notes", ""),
                "basis": unit.get("basis", ""),
            }
        )
    return stable_hash(
        {
            "case_id": translation.get("case_id"),
            "source_sha256": translation.get("source_sha256"),
            "target_language": translation.get("target_language"),
            "scope": translation.get("scope"),
            "units": units,
        }
    )


def source_content_fingerprint(source: Any) -> str:
    if not isinstance(source, dict):
        return stable_hash({})
    units = []
    for unit in source.get("units", []):
        if not isinstance(unit, dict):
            continue
        units.append(
            {
                "id": unit.get("id"),
                "page": unit.get("page"),
                "source_ref": unit.get("source_ref"),
                "kind": unit.get("kind"),
                "text": unit.get("text", ""),
            }
        )
    return stable_hash(
        {
            "case_id": source.get("case_id"),
            "source_sha256": source.get("source_sha256"),
            "target_language": source.get("target_language"),
            "units": units,
        }
    )


def required_unit_ids(source: dict[str, Any], translation: dict[str, Any]) -> list[str]:
    source_ids = [
        str(unit.get("id"))
        for unit in source.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    ]
    translation_ids = [
        str(unit.get("id"))
        for unit in translation.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    ]
    ids = translation_ids or source_ids
    scope = translation.get("scope", {}) if isinstance(translation, dict) else {}
    if isinstance(scope, dict) and str(scope.get("mode", "full")).lower() == "selected":
        declared = {
            str(unit_id)
            for unit_id in scope.get("required_unit_ids", [])
            if isinstance(unit_id, str)
        }
        return [unit_id for unit_id in ids if unit_id in declared]
    return ids


def progress_report(
    source: dict[str, Any], translation: dict[str, Any]
) -> dict[str, Any]:
    required = required_unit_ids(source, translation)
    by_id = {
        str(unit.get("id")): unit
        for unit in translation.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    pending: list[str] = []
    missing_basis: list[str] = []
    complete = 0
    for unit_id in required:
        unit = by_id.get(unit_id, {})
        target = str(unit.get("translation", "") or "").strip()
        basis = str(unit.get("basis", "") or "").strip()
        status = str(unit.get("status", "pending") or "pending").lower()
        if not target or status not in FINAL_UNIT_STATUSES:
            pending.append(unit_id)
            continue
        complete += 1
        if not basis:
            missing_basis.append(unit_id)
    total = len(required)
    return {
        "required_units": total,
        "complete_units": complete,
        "pending_units": len(pending),
        "completion_rate": round(complete / total, 4) if total else 0.0,
        "complete": bool(total) and not pending and not missing_basis,
        "pending_unit_ids": pending,
        "missing_basis_unit_ids": missing_basis,
    }


def unit_is_complete(unit: dict[str, Any]) -> bool:
    target = str(unit.get("translation", "") or "").strip()
    status = str(unit.get("status", "translated") or "translated").lower()
    basis = str(unit.get("basis", "") or "").strip()
    return bool(target) and status in FINAL_UNIT_STATUSES and bool(basis)


def batch_report(
    batch_dir: Path | None,
    translation: dict[str, Any],
    progress: dict[str, Any],
) -> dict[str, Any]:
    if batch_dir is None:
        return {
            "directory": None,
            "manifest_present": False,
            "planned_batches": 0,
            "response_templates": 0,
            "complete_responses": 0,
            "incomplete_responses": 0,
            "ready_to_merge": [],
            "first_incomplete_response": None,
            "request_budget_within_limit": None,
        }
    manifest = read_json(batch_dir / "manifest.json", {})
    paths = sorted(batch_dir.glob("batch-*.response.json"))
    by_id = {
        str(unit.get("id")): unit
        for unit in translation.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    complete_responses = 0
    incomplete_responses = 0
    first_incomplete: str | None = None
    ready_to_merge: list[str] = []
    for path in paths:
        response = read_json(path, {})
        units = [
            unit for unit in response.get("units", []) if isinstance(unit, dict)
        ]
        if not units:
            incomplete_responses += 1
            first_incomplete = first_incomplete or path.name
            continue
        units_ok = all(unit_is_complete(unit) for unit in units)
        review = response.get("review", {})
        review_ok = (
            str(response.get("schema_version", "")) != "translation-batch-response/v2"
            or (isinstance(review, dict) and review.get("completed") is True)
        )
        if not units_ok or not review_ok:
            incomplete_responses += 1
            first_incomplete = first_incomplete or path.name
            continue
        complete_responses += 1
        needs_merge = False
        for unit in units:
            unit_id = str(unit.get("id", ""))
            target = by_id.get(unit_id, {})
            if normalize(target.get("translation")) != normalize(unit.get("translation")):
                needs_merge = True
                break
        if needs_merge:
            ready_to_merge.append(path.name)
    return {
        "directory": str(batch_dir),
        "manifest_present": bool(manifest),
        "planned_batches": int(manifest.get("batch_count", len(paths)) or 0),
        "response_templates": len(paths),
        "complete_responses": complete_responses,
        "incomplete_responses": incomplete_responses,
        "ready_to_merge": ready_to_merge,
        "first_incomplete_response": first_incomplete,
        "request_budget_within_limit": (
            manifest.get("budget_plan", {}).get("within_budget")
            if isinstance(manifest.get("budget_plan"), dict)
            else None
        ),
    }


def source_health(
    source: dict[str, Any],
    translation: dict[str, Any],
    source_audit: dict[str, Any],
) -> dict[str, Any]:
    declared = str(source.get("source_sha256", "") or "") or None
    source_path_value = str(source.get("source_path", "") or "").strip()
    source_path = Path(source_path_value) if source_path_value else None
    actual = sha256_file(source_path) if source_path else None
    translation_hash = str(translation.get("source_sha256", "") or "") or None
    workspace_warnings = [
        str(item)
        for item in source_audit.get("workspace_warnings", [])
        if str(item).strip()
    ]
    source_units = {
        str(unit.get("id")): unit
        for unit in source.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    translation_units = {
        str(unit.get("id")): unit
        for unit in translation.get("units", [])
        if isinstance(unit, dict) and unit.get("id")
    }
    id_mismatch = bool(translation_units) and list(source_units) != list(translation_units)
    text_mismatch = False
    for unit_id in source_units.keys() & translation_units.keys():
        if normalize(source_units[unit_id].get("text")) != normalize(
            translation_units[unit_id].get("source")
        ):
            text_mismatch = True
            break
    actual_file_mismatch = bool(declared and actual and declared != actual)
    translation_mismatch = bool(
        declared and translation_hash and declared != translation_hash
    )
    drift = bool(
        actual_file_mismatch
        or translation_mismatch
        or id_mismatch
        or text_mismatch
        or any("does not match" in warning.lower() for warning in workspace_warnings)
    )
    return {
        "declared_sha256": declared,
        "actual_sha256": actual,
        "translation_bound_sha256": translation_hash,
        "hash_verification": (
            "match" if declared and actual and declared == actual else
            "mismatch" if declared and actual else
            "unverified" if declared else
            "not_declared"
        ),
        "drift": drift,
        "unit_ids_match": not id_mismatch,
        "source_text_matches": not text_mismatch,
        "workspace_warnings": workspace_warnings,
    }


def evidence_health(
    output_dir: Path,
    source_blocks_path: Path,
    translation: dict[str, Any],
) -> dict[str, Any]:
    translation_hash = translation_content_fingerprint(translation)
    source_blocks_hash = sha256_file(source_blocks_path)
    result_path = output_dir / "result.json"
    result_hash = sha256_file(result_path)
    check = read_json(output_dir / "translation-check.json", {})
    delivery = read_json(output_dir / "delivery-check.json", {})
    check_fp = check.get("content_fingerprints", {})
    check_current = bool(
        isinstance(check_fp, dict)
        and check_fp.get("translation_content_sha256") == translation_hash
        and check_fp.get("source_blocks_sha256") == source_blocks_hash
    )
    delivery_current = bool(
        delivery.get("translation_content_sha256") == translation_hash
        and delivery.get("source_blocks_sha256") == source_blocks_hash
        and delivery.get("result_sha256") == result_hash
    )
    stale = []
    if check and not check_current:
        stale.append("translation-check")
    if delivery and not delivery_current:
        stale.append("delivery-check")
    return {
        "translation_content_sha256": translation_hash,
        "source_blocks_sha256": source_blocks_hash,
        "result_sha256": result_hash,
        "translation_check": {
            "present": bool(check),
            "status": check.get("status"),
            "accepted": check.get("status") == "success",
            "valid_for_current_work": check_current,
        },
        "delivery_check": {
            "present": bool(delivery),
            "status": delivery.get("status"),
            "valid_for_current_work": delivery_current,
        },
        "stale_evidence": stale,
    }


def contract_health(
    preparation: dict[str, Any],
    output_dir: Path,
    result: dict[str, Any],
) -> dict[str, Any]:
    required = [
        str(field)
        for field in preparation.get("required_contract_fields", [])
        if isinstance(field, str)
    ]
    if not required:
        required = [
            str(field)
            for field in read_json(output_dir / "contract-fields.json", {}).get(
                "required_fields", []
            )
            if isinstance(field, str)
        ]
    values = read_json(output_dir / "contract-results.json", {})
    if not isinstance(values, dict):
        values = {}
    missing = []
    for field in required:
        value = values.get(field, result.get(field))
        if value is None or value == "" or value == [] or value == {}:
            missing.append(field)
        elif isinstance(value, str) and re.search(r"\b(?:TODO|TBD)\b|<[^>]+>", value):
            missing.append(field)
    return {
        "required_fields": required,
        "missing_fields": missing,
        "complete": not missing,
    }


def determine_phase(
    preparation: dict[str, Any],
    translation: dict[str, Any],
    progress: dict[str, Any],
    source_state: dict[str, Any],
    evidence: dict[str, Any],
    result: dict[str, Any],
    phase_hint: str | None,
) -> str:
    if str(preparation.get("status", "")).lower() == "failed":
        return "blocked"
    if source_state["drift"]:
        return "stale_source"
    if (
        str(result.get("status", "")).lower() == "success"
        and progress["complete"]
        and evidence["translation_check"]["valid_for_current_work"]
        and evidence["delivery_check"]["valid_for_current_work"]
    ):
        return "complete"
    if progress["complete"]:
        return "ready_to_finalize"
    if str(result.get("status", "")).lower() == "partial":
        return "checkpoint_delivery"
    if progress["complete_units"] > 0:
        return "translating"
    if translation.get("units"):
        return "initialized"
    if phase_hint:
        return phase_hint
    return "prepared"


def next_action(
    phase: str,
    progress: dict[str, Any],
    batches: dict[str, Any],
    contract: dict[str, Any],
    source_state: dict[str, Any],
) -> dict[str, Any]:
    if phase == "blocked":
        return {
            "command": "Read preparation.json and source-audit.json; repair extraction before translating.",
            "reason": "Preparation failed.",
            "stop_condition": "prepare_case.py completes and source-blocks.json contains units.",
        }
    if source_state["drift"]:
        return {
            "command": (
                "Rerun prepare_case.py for the current source, then migrate reviewed units by stable ID "
                "or run init_translation.py --force only in a disposable workspace."
            ),
            "reason": "The source or stable unit set changed after translation was prepared.",
            "stop_condition": "source-blocks.json, translation.json, and every reused unit share the new source identity.",
        }
    if phase == "prepared":
        return {
            "command": (
                "Run init_translation.py with source-blocks.json, confirm the glossary, "
                "then run prepare_batches.py."
            ),
            "reason": "The source is extracted but the translation workspace has not been initialized.",
            "stop_condition": "translation.json and glossary.json exist and the relevant terms are confirmed.",
        }
    if not progress["complete"]:
        if batches["first_incomplete_response"]:
            return {
                "command": f"Complete /app/work/translation-batches/{batches['first_incomplete_response']} and merge it.",
                "reason": f"{progress['pending_units']} required units remain.",
                "stop_condition": "The response contains every batch unit, review.completed is true, and merge_batches.py reports no errors.",
            }
        if batches["ready_to_merge"]:
            return {
                "command": "Run merge_batches.py, then translation_status.py.",
                "reason": "Completed response work is not yet merged.",
                "stop_condition": "translation.json contains the merged units and remaining work is unchanged or smaller.",
            }
        return {
            "command": (
                "Run prepare_batches.py without a fixed unit cap, then complete the first response template."
                if not batches["manifest_present"]
                else "Complete the first pending batch response, then merge it."
            ),
            "reason": f"{progress['pending_units']} required units remain.",
            "stop_condition": "A full batch is reviewed and merged without source drift.",
        }
    if not contract["complete"]:
        missing = ", ".join(contract["missing_fields"]) or "required contract fields"
        return {
            "command": "Fill contract-results.json from source evidence, then rerun finalize_case.py.",
            "reason": f"Missing or placeholder contract fields: {missing}.",
            "stop_condition": "Every required contract field has substantive source-grounded content.",
        }
    if phase == "complete":
        return {
            "command": "None. The final package is complete and its evidence is current.",
            "reason": "All units, contract fields, quality checks, and delivery checks pass.",
            "stop_condition": "No further action unless an input or output file changes.",
        }
    return {
        "command": (
            "Run finalize_case.py with the case contract, then read translation-check.json, "
            "delivery-check.json, job-state.json, and resume-brief.md."
        ),
        "reason": "All translation units are complete; final validation and assembly remain.",
        "stop_condition": "The finalizer exits 0 and result.json status is success.",
    }


def render_brief(state: dict[str, Any]) -> str:
    progress = state["progress"]
    evidence = state["evidence"]
    source = state["source"]
    handoff = state["handoff"]
    risks = handoff["risks"]
    lines = [
        "# Translation resume brief",
        "",
        f"- Case: `{state['case_id']}`",
        f"- Phase: `{state['phase']}`",
        f"- Revision: `{state['revision']}`",
        f"- Progress: `{progress['complete_units']}/{progress['required_units']}` required units",
        f"- Source hash: `{source.get('sha256') or 'not declared'}`",
        f"- Source drift: `{state['invalidation']['source_drift']}`",
        f"- Stale evidence: `{', '.join(evidence['stale_evidence']) or 'none'}`",
        "",
        "## Stop point",
        "",
        handoff["stop_point"],
        "",
        "## Next action",
        "",
        handoff["next_step"],
        "",
        f"Stop when: {handoff['next_acceptance']}",
        "",
        "## Read first",
        "",
    ]
    lines.extend(f"- `{path}`" for path in handoff["read_first"])
    lines.extend(["", "## Attention", ""])
    if risks:
        lines.extend(f"- {risk}" for risk in risks)
    else:
        lines.append("- No current blocking risk detected.")
    lines.extend(
        [
            "",
            "## Evidence freshness",
            "",
            f"- Translation check current: `{evidence['translation_check']['valid_for_current_work']}`",
            f"- Delivery check current: `{evidence['delivery_check']['valid_for_current_work']}`",
            f"- Contract complete: `{state['contract']['complete']}`",
            "",
        ]
    )
    return "\n".join(lines)


def build_state(
    output_dir: Path,
    batch_dir: Path | None = None,
    phase_hint: str | None = None,
) -> dict[str, Any]:
    source_blocks_path = output_dir / "source-blocks.json"
    source = read_json(source_blocks_path, {})
    translation = read_json(output_dir / "translation.json", {})
    source_audit = read_json(output_dir / "source-audit.json", {})
    preparation = read_json(output_dir / "preparation.json", {})
    result = read_json(output_dir / "result.json", {})
    progress = progress_report(source, translation)
    batches = batch_report(batch_dir, translation, progress)
    source_state = source_health(source, translation, source_audit)
    evidence = evidence_health(output_dir, source_blocks_path, translation)
    contract = contract_health(preparation, output_dir, result)
    phase = determine_phase(
        preparation, translation, progress, source_state, evidence, result, phase_hint
    )
    action = next_action(phase, progress, batches, contract, source_state)
    case_id = (
        source.get("case_id")
        or translation.get("case_id")
        or result.get("case_id")
        or preparation.get("case_id")
    )

    risks: list[str] = []
    if source_state["drift"]:
        risks.append(
            "Source drift invalidates the existing translation and evidence; do not continue as if it matched."
        )
    if evidence["stale_evidence"]:
        risks.append(
            "Stale reports: " + ", ".join(evidence["stale_evidence"])
            + ". Rerun the corresponding checks before using them as acceptance."
        )
    review_queue = source_audit.get("visual_review_queue", [])
    if review_queue:
        pages = ", ".join(str(item.get("page")) for item in review_queue if isinstance(item, dict))
        risks.append(f"Visual review remains required for page(s): {pages}.")
    if source_state["workspace_warnings"]:
        risks.extend(source_state["workspace_warnings"])
    if contract["missing_fields"]:
        risks.append(
            "Missing or placeholder contract fields: "
            + ", ".join(contract["missing_fields"])
        )
    if batches["request_budget_within_limit"] is False:
        risks.append(
            "The batch plan is outside the 64-request budget; narrow scope or deliver an honest partial result."
        )
    if phase == "checkpoint_delivery":
        risks.append(
            "The current result.json is a checkpoint partial result, not a complete translation."
        )

    read_first = [
        name
        for name in (
            "case-brief.md",
            "source-audit.json",
            "translation-progress.json",
            "human-confirmation.md",
            "translation-check.json",
            "delivery-check.json",
            "result.json",
        )
        if (output_dir / name).is_file()
    ]
    stop_point = (
        f"{progress['complete_units']}/{progress['required_units']} required units complete; "
        f"phase={phase}; pending={progress['pending_units']}; "
        f"source_drift={source_state['drift']}; "
        f"stale_evidence={','.join(evidence['stale_evidence']) or 'none'}."
    )
    body = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "phase": phase,
        "continuity_origin": CONTINUITY_ORIGIN,
        "source": {
            "path": source.get("source_path"),
            "sha256": source.get("source_sha256"),
            "content_fingerprint": source_content_fingerprint(source),
            "page_count": source.get("page_count"),
            "unit_count": int(source.get("unit_count", 0) or 0),
            "hash_verification": source_state["hash_verification"],
            "unit_ids_match": source_state["unit_ids_match"],
            "source_text_matches": source_state["source_text_matches"],
        },
        "scope": translation.get("scope", {"mode": "uninitialized"}),
        "progress": progress,
        "batches": batches,
        "evidence": evidence,
        "contract": contract,
        "invalidation": {
            "source_drift": source_state["drift"],
            "workspace_warnings": source_state["workspace_warnings"],
            "stale_evidence": evidence["stale_evidence"],
        },
        "handoff": {
            "stop_point": stop_point,
            "next_step": action["command"],
            "why": action["reason"],
            "next_acceptance": action["stop_condition"],
            "read_first": read_first,
            "risks": risks,
        },
        "next_action": action,
    }
    previous = read_json(output_dir / "job-state.json", {})
    previous_comparable = dict(previous) if isinstance(previous, dict) else {}
    previous_comparable.pop("revision", None)
    previous_comparable.pop("updated_at", None)
    changed = previous_comparable != body
    body["revision"] = (
        int(previous.get("revision", 0) or 0) + 1
        if changed
        else int(previous.get("revision", 0) or 0)
    )
    body["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return body


def write_state(
    output_dir: Path,
    batch_dir: Path | None = None,
    phase_hint: str | None = None,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    state = build_state(output_dir, batch_dir, phase_hint)
    state_path = output_dir / "job-state.json"
    state_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "resume-brief.md").write_text(
        render_brief(state), encoding="utf-8"
    )
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--batch-dir", default=None)
    parser.add_argument("--phase-hint", default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    batch_dir = Path(args.batch_dir) if args.batch_dir else None
    state = write_state(output_dir, batch_dir, args.phase_hint)
    if not args.quiet:
        print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
