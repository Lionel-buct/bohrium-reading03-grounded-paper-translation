#!/usr/bin/env python3
"""Shared helpers for case-specific output-contract detection and validation."""

from __future__ import annotations

import re
from typing import Any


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
PLACEHOLDER_VALUES = {
    "todo",
    "tbd",
    "placeholder",
    "fill me",
    "fill this",
    "待填写",
    "待补充",
    "未填写",
    "未完成",
    "...",
}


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
    required = (
        set(contract.get("required", []))
        if isinstance(contract, dict) and isinstance(contract.get("required"), list)
        else set()
    )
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


def is_placeholder(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        compact = re.sub(r"\s+", " ", value).strip()
        if not compact or compact.casefold() in PLACEHOLDER_VALUES:
            return True
        if re.fullmatch(r"<[^>]*>", compact):
            return True
        if re.fullmatch(r"\{\{.*\}\}", compact):
            return True
        if re.fullmatch(r"\$\{.*\}", compact):
            return True
        return False
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def validate_contract_fields(case: Any, result: Any) -> dict[str, Any]:
    contract = find_contract(case) if isinstance(case, dict) else None
    required_fields = contract_required_fields(contract)
    result_object = result if isinstance(result, dict) else {}
    missing = [field for field in required_fields if field not in result_object]
    placeholders = [
        field
        for field in required_fields
        if field in result_object and is_placeholder(result_object[field])
    ]
    status = (
        "not_applicable"
        if not required_fields
        else "success"
        if not missing and not placeholders
        else "failed"
    )
    return {
        "status": status,
        "required_fields": required_fields,
        "missing_fields": missing,
        "placeholder_fields": placeholders,
        "field_count": len(required_fields),
    }
