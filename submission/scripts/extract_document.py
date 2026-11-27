#!/usr/bin/env python3
"""Extract a source document into stable, page-aware translation units."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".tex", ".rst"}
DOCUMENT_SUFFIXES = {".pdf", ".docx", *TEXT_SUFFIXES}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "output", "source-pages"}
HEADING_TERMS = {
    "abstract",
    "summary",
    "introduction",
    "background",
    "related work",
    "methods",
    "method",
    "materials and methods",
    "results",
    "discussion",
    "conclusion",
    "conclusions",
    "references",
    "acknowledgements",
    "acknowledgments",
    "review",
    "article",
    "perspective",
    "editorial",
    "data availability",
    "code availability",
    "author contributions",
    "competing interests",
    "supplementary information",
    "附录",
    "参考文献",
    "摘要",
    "引言",
    "方法",
    "结果",
    "讨论",
    "结论",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_case_hints(case: dict[str, Any]) -> list[str]:
    hints: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            if value.lower().endswith(tuple(DOCUMENT_SUFFIXES)):
                hints.append(value)
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(case)
    return hints


def iter_input_files(input_dir: Path) -> list[Path]:
    files: list[Path] = []
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
        for name in names:
            if name.casefold() in {"task.md", "readme.md"}:
                continue
            path = Path(root) / name
            if path.suffix.lower() in DOCUMENT_SUFFIXES and not path.is_symlink():
                files.append(path)
    return files


def discover_source(input_dir: Path, requested: str | None, case: dict[str, Any]) -> tuple[Path, list[Path]]:
    if requested:
        path = Path(requested)
        if not path.is_absolute():
            path = input_dir / path
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Requested source does not exist: {path}")
        return path, []

    candidates = iter_input_files(input_dir)
    if not candidates:
        raise FileNotFoundError(f"No supported document found under {input_dir}")

    hints = " ".join(load_case_hints(case)).lower()
    scored: list[tuple[int, int, Path]] = []
    for path in candidates:
        suffix_rank = {".pdf": 40, ".docx": 30, ".tex": 20}.get(path.suffix.lower(), 10)
        hint_rank = 20 if path.name.lower() in hints or path.stem.lower() in hints else 0
        scored.append((suffix_rank + hint_rank, path.stat().st_size, path))
    scored.sort(reverse=True)
    selected = scored[0][2]
    alternatives = [item[2] for item in scored[1:]]
    return selected, alternatives


def run_command(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        check=False,
    )


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def float_attr(element: ET.Element, name: str) -> float | None:
    value = element.attrib.get(name)
    if value is None:
        lower = {key.lower(): item for key, item in element.attrib.items()}
        value = lower.get(name.lower())
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def normalize_text(value: str) -> str:
    value = value.replace("\u00ad", "")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    return value.strip()


def parse_pdf_bbox(xml_path: Path) -> list[dict[str, Any]]:
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError):
        return []

    pages: list[dict[str, Any]] = []
    page_index = 0
    for page_element in root.iter():
        if local_name(page_element.tag) != "page":
            continue
        page_index += 1
        page_number = page_index
        blocks: list[dict[str, Any]] = []
        for block_element in page_element.iter():
            if local_name(block_element.tag) != "block":
                continue
            lines: list[str] = []
            for line_element in block_element.iter():
                if local_name(line_element.tag) != "line":
                    continue
                words: list[str] = []
                for word_element in line_element.iter():
                    if local_name(word_element.tag) == "word":
                        words.append(normalize_text("".join(word_element.itertext())))
                line_text = normalize_text(" ".join(word for word in words if word))
                if line_text:
                    lines.append(line_text)
            text = normalize_text("\n".join(lines))
            if not text:
                continue
            bbox = [
                float_attr(block_element, "xMin"),
                float_attr(block_element, "yMin"),
                float_attr(block_element, "xMax"),
                float_attr(block_element, "yMax"),
            ]
            blocks.append(
                {
                    "block_index": len(blocks) + 1,
                    "bbox": bbox,
                    "text": text,
                }
            )
        pages.append(
            {
                "page": page_number,
                "width": float_attr(page_element, "width"),
                "height": float_attr(page_element, "height"),
                "blocks": blocks,
            }
        )
    return pages


def split_long_text(text: str, limit: int = 3500) -> list[str]:
    text = normalize_text(text)
    if len(text) <= limit:
        return [text] if text else []
    paragraphs = [normalize_text(part) for part in re.split(r"\n\s*\n", text) if normalize_text(part)]
    if len(paragraphs) > 1:
        parts: list[str] = []
        current: list[str] = []
        size = 0
        for paragraph in paragraphs:
            if current and size + len(paragraph) > limit:
                parts.append("\n\n".join(current))
                current = []
                size = 0
            current.append(paragraph)
            size += len(paragraph)
        if current:
            parts.append("\n\n".join(current))
        if all(len(part) <= limit for part in parts):
            return parts

    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    parts = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > limit:
            parts.append(current.strip())
            current = ""
        current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return [part for part in parts if part]


def extract_pdf(path: Path) -> tuple[list[dict[str, Any]], str, list[str]]:
    notes: list[str] = []
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        raise RuntimeError("pdftotext is required for PDF extraction but was not found")

    with tempfile.TemporaryDirectory(prefix="translation-extract-") as temporary:
        temp = Path(temporary)
        bbox_path = temp / "source.html"
        process = run_command(
            [pdftotext, "-bbox-layout", "-enc", "UTF-8", str(path), str(bbox_path)]
        )
        if process.returncode == 0 and bbox_path.exists():
            pages = parse_pdf_bbox(bbox_path)
            if pages and any(page.get("blocks") for page in pages):
                notes.append("Extracted page-aware blocks with pdftotext -bbox-layout.")
                return pages, "pdf-pdftotext-bbox", notes
            notes.append("BBox extraction returned no text; falling back to layout text.")
        else:
            notes.append(
                "BBox extraction failed; falling back to layout text. "
                f"stderr={process.stderr.strip()[:300]}"
            )

        layout_process = run_command([pdftotext, "-layout", "-enc", "UTF-8", str(path), "-"])
        if layout_process.returncode != 0:
            raise RuntimeError(f"pdftotext failed: {layout_process.stderr.strip()[:500]}")
        raw_pages = layout_process.stdout.replace("\r\n", "\n").split("\f")
        if raw_pages and not raw_pages[-1].strip():
            raw_pages.pop()
        pages = []
        for page_number, raw_page in enumerate(raw_pages, start=1):
            paragraphs = [
                normalize_text(part)
                for part in re.split(r"\n\s*\n", raw_page)
                if normalize_text(part)
            ]
            if not paragraphs and normalize_text(raw_page):
                paragraphs = [normalize_text(raw_page)]
            blocks = []
            for paragraph in paragraphs:
                for part in split_long_text(paragraph):
                    blocks.append(
                        {
                            "block_index": len(blocks) + 1,
                            "bbox": None,
                            "text": part,
                        }
                    )
            pages.append(
                {
                    "page": page_number,
                    "width": None,
                    "height": None,
                    "blocks": blocks,
                }
            )
        return pages, "pdf-pdftotext-layout", notes


def docx_text(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        try:
            xml_bytes = archive.read("word/document.xml")
        except KeyError as exc:
            raise RuntimeError("DOCX does not contain word/document.xml") from exc
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for element in root.iter():
        if local_name(element.tag) != "p":
            continue
        texts = [
            "".join(child.itertext())
            for child in element.iter()
            if local_name(child.tag) == "t"
        ]
        value = normalize_text("".join(texts))
        if value:
            paragraphs.append(value)
    return paragraphs


def extract_docx(path: Path) -> list[dict[str, Any]]:
    paragraphs = docx_text(path)
    blocks = []
    for paragraph in paragraphs:
        for part in split_long_text(paragraph):
            blocks.append(
                {
                    "block_index": len(blocks) + 1,
                    "bbox": None,
                    "text": part,
                }
            )
    return [{"page": 1, "width": None, "height": None, "blocks": blocks}] if blocks else []


def extract_text(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    paragraphs = [
        normalize_text(part)
        for part in re.split(r"\n\s*\n+", text)
        if normalize_text(part)
    ]
    blocks = []
    for paragraph in paragraphs:
        for part in split_long_text(paragraph):
            blocks.append(
                {
                    "block_index": len(blocks) + 1,
                    "bbox": None,
                    "text": part,
                }
            )
    return [{"page": 1, "width": None, "height": None, "blocks": blocks}] if blocks else []


def extract_ocr_pages(source_path: Path, ocr_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Build page-aware blocks from one OCR text file per page."""
    if not ocr_dir.is_dir():
        raise FileNotFoundError(f"OCR text directory does not exist: {ocr_dir}")
    candidates = sorted(
        path
        for path in ocr_dir.iterdir()
        if path.is_file() and path.suffix.lower() in {".txt", ".md"}
    )
    if not candidates:
        raise RuntimeError(f"No OCR text files found under {ocr_dir}")

    page_blocks: dict[int, list[dict[str, Any]]] = {}
    for fallback_number, path in enumerate(candidates, start=1):
        number_match = re.search(r"(\d+)(?!.*\d)", path.stem)
        page_number = int(number_match.group(1)) if number_match else fallback_number
        if page_number < 1 or page_number in page_blocks:
            raise RuntimeError(f"Invalid or duplicate OCR page number: {page_number}")
        raw_text = path.read_text(encoding="utf-8", errors="replace")
        paragraphs = [
            normalize_text(part)
            for part in re.split(r"\n\s*\n+", raw_text)
            if normalize_text(part)
        ]
        blocks: list[dict[str, Any]] = []
        for paragraph in paragraphs:
            for part in split_long_text(paragraph):
                blocks.append(
                    {
                        "block_index": len(blocks) + 1,
                        "bbox": None,
                        "text": part,
                    }
                )
        page_blocks[page_number] = blocks

    maximum_page = max(page_blocks)
    missing_pages = sorted(set(range(1, maximum_page + 1)) - set(page_blocks))
    pages = [
        {
            "page": page_number,
            "width": None,
            "height": None,
            "blocks": page_blocks.get(page_number, []),
        }
        for page_number in range(1, maximum_page + 1)
    ]
    notes = [
        "Built source units from platform OCR page text; verify uncertain glyphs against rendered pages."
    ]
    if missing_pages:
        notes.append("OCR page files are missing for pages: " + ", ".join(map(str, missing_pages)))
    return pages, notes


def classify_block(text: str, bbox: Any = None) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    lowered = compact.lower()
    if not compact:
        return "empty"
    if re.match(r"^(figure|fig\.|table)\s*\d+", lowered):
        return "caption"
    if lowered in HEADING_TERMS:
        return "heading"
    if re.match(r"^#{1,6}\s+\S", compact):
        return "heading"
    if isinstance(bbox, list) and len(bbox) == 4:
        try:
            block_height = abs(float(bbox[3]) - float(bbox[1]))
            block_top = float(bbox[1])
            block_width = abs(float(bbox[2]) - float(bbox[0]))
            if (
                block_height >= 20
                and block_width > 300
                and block_top < 150
                and len(compact) <= 160
                and compact[:1].isupper()
            ):
                return "heading"
        except (TypeError, ValueError):
            pass
    if len(compact) <= 120:
        if re.match(r"^(?:\d+(?:\.\d+)*\.|[ivxlcdm]+\.)\s+\S", compact, re.IGNORECASE):
            return "heading"
        words = compact.split()
        if (
            1 <= len(words) <= 8
            and not re.search(r"[.!?。！？;:|]$", compact)
            and not re.search(r"\d", compact)
            and words[0].isupper()
            and len(words[0]) >= 2
        ):
            return "heading"
        letters = [char for char in compact if char.isalpha()]
        upper_ratio = (
            sum(char.isupper() for char in letters) / len(letters) if letters else 0.0
        )
        if 1 < len(compact.split()) <= 12 and upper_ratio > 0.72:
            return "heading"
    if "\\begin{equation}" in compact or re.search(r"\$\$?[^$]+\$\$?", compact):
        return "equation"
    return "body"


def build_units(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for page in pages:
        page_number = page["page"]
        for block in page["blocks"]:
            text = normalize_text(block["text"])
            if not text:
                continue
            for part_index, part in enumerate(split_long_text(text), start=1):
                unit_id = f"p{page_number:03d}-b{block['block_index']:03d}"
                if part_index > 1:
                    unit_id += f"-s{part_index:02d}"
                bbox = block.get("bbox")
                units.append(
                    {
                        "id": unit_id,
                        "page": page_number,
                        "block_index": block["block_index"],
                        "part_index": part_index,
                        "bbox": bbox,
                        "source_ref": (
                            f"p.{page_number} block {block['block_index']}"
                            + (f" part {part_index}" if part_index > 1 else "")
                        ),
                        "kind": classify_block(part, bbox),
                        "text": part,
                        "char_count": len(part),
                    }
                )
    return units


def write_page_texts(pages: list[dict[str, Any]], target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for page in pages:
        text = "\n\n".join(block["text"] for block in page["blocks"])
        (target / f"page-{page['page']:03d}.txt").write_text(text + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract a PDF, DOCX, or text document into page-aware source blocks."
    )
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--case-json", default="/input/case.json")
    parser.add_argument("--source", default=None, help="Explicit source document path")
    parser.add_argument(
        "--ocr-dir",
        default=None,
        help="Directory of platform OCR page text files; bypasses PDF text extraction.",
    )
    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    case = read_json(Path(args.case_json))

    try:
        source_path, alternatives = discover_source(input_dir, args.source, case)
        suffix = source_path.suffix.lower()
        if args.ocr_dir:
            pages, notes = extract_ocr_pages(source_path, Path(args.ocr_dir).resolve())
            extraction_method = "platform-ocr-page-text"
        elif suffix == ".pdf":
            pages, extraction_method, notes = extract_pdf(source_path)
        elif suffix == ".docx":
            pages = extract_docx(source_path)
            extraction_method = "docx-ooxml"
            notes = ["Extracted paragraph text from DOCX; page numbers are not authoritative."]
        else:
            pages = extract_text(source_path)
            extraction_method = "plain-text"
            notes = ["Extracted text blocks; page numbers are not authoritative."]
        units = build_units(pages)
        if not units:
            raise RuntimeError("No translatable text was extracted from the selected document")

        for unit in units:
            unit["status"] = "pending"

        write_page_texts(pages, output_dir / "source-pages")
        report = {
            "schema_version": "source-blocks/v1",
            "case_id": case.get("case_id") or case.get("id"),
            "source_path": str(source_path),
            "source_type": suffix.lstrip("."),
            "source_sha256": sha256_file(source_path),
            "extraction_method": extraction_method,
            "notes": notes,
            "page_count": len(pages),
            "unit_count": len(units),
            "alternatives": [str(path) for path in alternatives],
            "target_language": case.get("target_language")
            or case.get("output_language")
            or "zh-CN",
            "pages": pages,
            "units": units,
        }
        target = output_dir / "source-blocks.json"
        target.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    "status": "success",
                    "source": str(source_path),
                    "method": extraction_method,
                    "pages": len(pages),
                    "units": len(units),
                    "output": str(target),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except (FileNotFoundError, RuntimeError, zipfile.BadZipFile, OSError) as exc:
        report = {
            "schema_version": "source-blocks/v1",
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "error": str(exc),
        }
        target = output_dir / "source-blocks.json"
        target.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
