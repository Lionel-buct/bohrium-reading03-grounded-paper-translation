#!/usr/bin/env python3
"""Validate the portable Skill bundle against the platform resource limits."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
BLOCKED_NAMES = {"__pycache__", ".git", ".svn", ".hg", "node_modules"}
BLOCKED_SUFFIXES = {".pyc", ".pyo", ".so", ".dll", ".dylib"}
LOCAL_PATH_PATTERNS = [
    re.compile(r"\b[A-Za-z]:\\Users\\[^\\\s]+", re.IGNORECASE),
    re.compile(r"/Users/[^/\s]+/"),
    re.compile(r"\b[A-Za-z]:\\OneDrive\\", re.IGNORECASE),
]
SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bhht_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~-]{16,}\b", re.IGNORECASE),
]


def validate_skill_frontmatter(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "SKILL.md is not readable UTF-8 text."
    if not text.startswith("---\n"):
        return "SKILL.md must start with YAML frontmatter."
    end = text.find("\n---\n", 4)
    if end < 0:
        return "SKILL.md YAML frontmatter is not closed."
    metadata = text[4:end]
    values: dict[str, str] = {}
    for line in metadata.splitlines():
        if not line.strip() or line.startswith((" ", "\t")):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("'\"")
    name = values.get("name", "")
    description = values.get("description", "")
    if not name or not description:
        return "SKILL.md frontmatter must define non-empty name and description values."
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) is None:
        return "SKILL.md name must use lowercase letters, digits, and hyphens."
    return None


def add_issue(
    issues: list[dict[str, Any]], severity: str, code: str, message: str, path: str | None = None
) -> None:
    entry: dict[str, Any] = {"severity": severity, "code": code, "message": message}
    if path:
        entry["path"] = path
    issues.append(entry)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--report", default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    issues: list[dict[str, Any]] = []
    files: list[Path] = []
    if not root.is_dir():
        add_issue(issues, "error", "root_missing", "Submission root is not a directory.")
    else:
        skill = root / "SKILL.md"
        if not skill.is_file():
            add_issue(issues, "error", "skill_missing", "SKILL.md is missing.")
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                add_issue(
                    issues,
                    "error",
                    "symlink_forbidden",
                    "The bundle must not contain symbolic links.",
                    path.relative_to(root).as_posix(),
                )
                continue
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            files.append(path)
            if any(part in BLOCKED_NAMES for part in relative.parts):
                add_issue(
                    issues,
                    "error",
                    "generated_cache",
                    "Generated caches and dependency directories must not be submitted.",
                    relative.as_posix(),
                )
            if path.suffix.lower() in BLOCKED_SUFFIXES:
                add_issue(
                    issues,
                    "error",
                    "binary_resource",
                    "The Skill bundle permits UTF-8 text resources only.",
                    relative.as_posix(),
                )
            if relative.as_posix() == "SKILL.md":
                frontmatter_error = validate_skill_frontmatter(path)
                if frontmatter_error:
                    add_issue(
                        issues,
                        "error",
                        "skill_frontmatter_invalid",
                        frontmatter_error,
                        "SKILL.md",
                    )

    total_bytes = sum(path.stat().st_size for path in files)
    if len(files) > MAX_FILES:
        add_issue(
            issues,
            "error",
            "file_count_exceeded",
            f"Found {len(files)} files; the limit is {MAX_FILES}.",
        )
    if total_bytes > MAX_TOTAL_BYTES:
        add_issue(
            issues,
            "error",
            "total_size_exceeded",
            f"Total size is {total_bytes} bytes; the limit is {MAX_TOTAL_BYTES}.",
        )

    file_rows: list[dict[str, Any]] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            add_issue(
                issues,
                "error",
                "file_size_exceeded",
                f"File size is {size} bytes; the limit is {MAX_FILE_BYTES}.",
                relative,
            )
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            add_issue(
                issues,
                "error",
                "not_utf8",
                "Every submitted resource must be valid UTF-8 text.",
                relative,
            )
            text = ""
        for pattern in LOCAL_PATH_PATTERNS:
            if relative == "scripts/check_bundle.py":
                break
            if pattern.search(text):
                add_issue(
                    issues,
                    "error",
                    "local_author_path",
                    "The bundle contains a local author path that will not work for other users.",
                    relative,
                )
                break
        for pattern in SECRET_PATTERNS:
            if relative == "scripts/check_bundle.py":
                break
            if pattern.search(text):
                add_issue(
                    issues,
                    "error",
                    "credential_pattern",
                    "The bundle appears to contain a credential or access token.",
                    relative,
                )
                break
        file_rows.append({"path": relative, "bytes": size})

    error_count = sum(issue["severity"] == "error" for issue in issues)
    report = {
        "schema_version": "skill-bundle-check/v1",
        "root": str(root),
        "status": "success" if error_count == 0 else "failed",
        "file_count": len(files),
        "total_bytes": total_bytes,
        "limits": {
            "max_files": MAX_FILES,
            "max_file_bytes": MAX_FILE_BYTES,
            "max_total_bytes": MAX_TOTAL_BYTES,
            "utf8_text_only": True,
            "symlinks": False,
        },
        "error_count": error_count,
        "issues": issues,
        "files": file_rows,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if error_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
