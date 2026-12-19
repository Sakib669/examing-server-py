"""Local PDF preparation engine using PyMuPDF and Pillow. No network calls."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pymupdf as fitz
from PIL import Image

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
QUESTION_RE = re.compile(r"^([0-9০-৯]+)\s*[.)।]\s*(.*)$")
ANSWER_RE = re.compile(r"^(?:উত্তর|সঠিক\s*উত্তর|Answer|Ans)\s*[:：\-]?\s*([কখগঘA-Da-d])")
OPTION_RE = re.compile(r"(?:^|\s)([কখগঘA-Da-d])\s*[).।]\s*")
OPTION_KEYS = ["ক", "খ", "গ", "ঘ", "ঙ", "A", "B", "C", "D", "E", "a", "b", "c", "d", "e"]


def _open(path: str | Path) -> fitz.Document:
    return fitz.open(str(path))


def inspect_pdf(path: str | Path) -> dict:
    file_path = Path(path)
    with _open(file_path) as doc:
        pages = []
        for index, page in enumerate(doc):
            text = page.get_text("text").strip()
            image_count = len(page.get_images(full=True))
            pages.append(
                {
                    "page": index + 1,
                    "textLength": len(text),
                    "imageCount": image_count,
                    "likelyScanned": len(text) < 20 and image_count > 0,
                }
            )
    scanned_pages = sum(1 for page in pages if page["likelyScanned"])
    return {
        "file": file_path.name,
        "fileSize": file_path.stat().st_size,
        "pageCount": len(pages),
        "textPages": sum(1 for page in pages if page["textLength"] >= 20),
        "scannedPages": scanned_pages,
        "isScanned": bool(pages) and scanned_pages == len(pages),
        "pages": pages,
    }


def render_page_webp(
    path: str | Path, page_index: int, out_path: str | Path, max_width: int = 1400
) -> dict:
    with _open(path) as doc:
        page = doc[page_index]
        page_width = page.rect.width or 1
        zoom = min(max_width / page_width, 4.0)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        if image.width > max_width:
            ratio = max_width / image.width
            image = image.resize(
                (max_width, max(1, round(image.height * ratio))), Image.Resampling.LANCZOS
            )
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target, format="WEBP", quality=80)
        return {
            "path": str(target),
            "page": page_index + 1,
            "width": image.width,
            "height": image.height,
            "bytes": target.stat().st_size,
        }


def _split_options(line: str) -> list[tuple[str, str]] | None:
    matches = list(OPTION_RE.finditer(line))
    if not matches:
        return None
    if matches[0].start() != 0 and len(matches) < 2:
        return None
    options: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
        text = line[match.end() : end].strip()
        key = match.group(1)
        if text:
            options.append((key, text))
    return options or None


def extract_questions(path: str | Path) -> dict:
    doc = _open(path)
    warnings: list[str] = []
    questions: list[dict] = []
    current: dict | None = None
    scanned_pages: list[int] = []

    def finalize() -> None:
        nonlocal current
        if current is None:
            return
        number = current["questionNo"]
        if len(current["options"]) < 2:
            warnings.append(f"Question {number}: fewer than 2 options parsed; skipped")
            current = None
            return
        if len(current["options"]) > 6:
            warnings.append(f"Question {number}: more than 6 options; extra options ignored")
            current["options"] = current["options"][:6]
        key_list = [key for key, _ in current["options"]]
        if len(set(key_list)) != len(key_list):
            warnings.append(f"Question {number}: duplicate option keys; skipped")
            current = None
            return
        if current["correct_key"] not in key_list:
            if current["correct_key"] is not None:
                warnings.append(
                    f"Question {number}: answer key not in options; defaulted to first option"
                )
            else:
                warnings.append(
                    f"Question {number}: answer not found; defaulted to first option"
                )
            current["correct_key"] = key_list[0]
        questions.append(
            {
                "questionNo": number,
                "bodyText": current["body"].strip() or f"Question {number}",
                "options": [
                    {"key": key, "text": text} for key, text in current["options"]
                ],
                "correctKey": current["correct_key"],
                "chapterNameBn": None,
                "solutions": [],
            }
        )
        current = None

    try:
        for page_index, page in enumerate(doc):
            text = page.get_text("text", sort=True)
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if not lines:
                if page.get_images(full=True):
                    scanned_pages.append(page_index + 1)
                continue

            for line in lines:
                question_match = QUESTION_RE.match(line)
                if question_match:
                    finalize()
                    number = int(question_match.group(1).translate(BN_DIGITS))
                    rest = question_match.group(2).strip()
                    current = {
                        "questionNo": number,
                        "body": "",
                        "options": [],
                        "correct_key": None,
                    }
                    inline = _split_options(rest)
                    if inline:
                        current["options"] = inline
                    else:
                        current["body"] = rest
                    continue

                if current is None:
                    continue

                answer_match = ANSWER_RE.match(line)
                if answer_match:
                    current["correct_key"] = answer_match.group(1)
                    continue

                options = _split_options(line)
                if options:
                    current["options"].extend(options)
                    continue

                if not current["options"]:
                    current["body"] = (current["body"] + " " + line).strip()
                else:
                    key, text = current["options"][-1]
                    current["options"][-1] = (key, (text + " " + line).strip())

            finalize()
    finally:
        doc.close()

    for page_number in scanned_pages:
        warnings.append(
            f"Page {page_number} appears scanned (no extractable text); OCR not run in offline mode"
        )
    return {"questions": questions, "warnings": warnings}


def extract_figures(path: str | Path, out_dir: str | Path, max_width: int = 1400) -> list[dict]:
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    figures: list[dict] = []
    seen_xrefs: set[int] = set()

    with _open(path) as doc:
        for page_index, page in enumerate(doc):
            images = page.get_images(full=True)
            if not images:
                continue
            for image_index, image_info in enumerate(images, start=1):
                xref = image_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    raw = doc.extract_image(xref)
                    image = Image.open(io.BytesIO(raw["image"]))
                    image.load()
                    if image.mode not in ("RGB", "RGBA"):
                        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    image.thumbnail((max_width, max_width), Image.Resampling.LANCZOS)
                    output_path = target_dir / f"p{page_index + 1}-img{image_index}.webp"
                    image.save(output_path, format="WEBP", quality=80)
                    figures.append(
                        {
                            "page": page_index + 1,
                            "kind": "embedded",
                            "path": str(output_path),
                            "width": image.width,
                            "height": image.height,
                            "bytes": output_path.stat().st_size,
                        }
                    )
                except Exception:
                    continue

            page_render = render_page_webp(
                path, page_index, target_dir / f"p{page_index + 1}-page.webp", max_width
            )
            page_render["kind"] = "page"
            figures.append(page_render)

    return figures
