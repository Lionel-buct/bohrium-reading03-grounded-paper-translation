#!/usr/bin/env python3
"""Render selected PDF pages for visual verification of tables and equations."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {}


def parse_pages(value: str, maximum: int) -> list[int]:
    pages: set[int] = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
            if start > end:
                start, end = end, start
            pages.update(range(start, end + 1))
        else:
            pages.add(int(part))
    return sorted(page for page in pages if 1 <= page <= maximum)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-blocks", default="/app/output/source-blocks.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--page", default=None, help="Pages such as 1,3-5")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--dpi", type=int, default=130)
    args = parser.parse_args()

    source_blocks = read_json(Path(args.source_blocks))
    source_value = source_blocks.get("source_path")
    if not source_value:
        raise SystemExit("No source_path in source-blocks.json")
    source = Path(str(source_value))
    if source.suffix.lower() != ".pdf" or not source.is_file():
        raise SystemExit("Visual rendering requires an existing source PDF")

    maximum = int(source_blocks.get("page_count", 1) or 1)
    if args.all:
        pages = list(range(1, maximum + 1))
    elif args.page:
        pages = parse_pages(args.page, maximum)
    else:
        raise SystemExit("Pass --page 1,3-5 or --all")

    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise SystemExit("pdftoppm was not found")

    output_dir = Path(args.output_dir) / "source-pages" / "rendered"
    output_dir.mkdir(parents=True, exist_ok=True)
    rendered = []
    for page in pages:
        prefix = output_dir / f"page-{page:03d}"
        process = subprocess.run(
            [
                pdftoppm,
                "-f",
                str(page),
                "-l",
                str(page),
                "-r",
                str(max(72, min(args.dpi, 300))),
                "-png",
                "-singlefile",
                str(source),
                str(prefix),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        image_path = prefix.with_suffix(".png")
        rendered.append(
            {
                "page": page,
                "path": image_path.relative_to(Path(args.output_dir)).as_posix(),
                "exists": image_path.exists(),
                "returncode": process.returncode,
                "stderr": process.stderr.strip()[:500] if process.stderr else "",
            }
        )

    manifest = {
        "schema_version": "source-page-render/v1",
        "source_path": str(source),
        "dpi": max(72, min(args.dpi, 300)),
        "pages": rendered,
        "success": all(item["exists"] and item["returncode"] == 0 for item in rendered),
    }
    target = Path(args.output_dir) / "render-manifest.json"
    target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
