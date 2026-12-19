"""Generate two local sample PDFs in gitignored local-pdfs/."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "local-pdfs"

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
    "/home/sakib/.local/share/fonts/kalpurush.ttf",
    "/home/sakib/.local/share/fonts/SolaimanLipi_22-02-2012.ttf",
]

SAMPLE_TEXT = """১. বাংলাদেশের রাজধানীর নাম কী?
ক) ঢাকা
খ) চট্টগ্রাম
গ) খুলনা
ঘ) রাজশাহী
উত্তর: ক

২. নিচের চিত্রটি কোন যন্ত্রের?
ক) মাইক্রোস্কোপ
খ) ব্যারোমিটার
গ) থার্মোমিটার
ঘ) অ্যামিটার
উত্তর: ঘ

৩. $\\frac{1}{2} + \\frac{1}{4}$ এর মান কত?
ক) ১/২
খ) ৩/৪
গ) ১/৪
ঘ) ১
উত্তর: খ
"""


def _font_file() -> str | None:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def _figure_png() -> bytes:
    image = Image.new("RGB", (320, 160), (240, 246, 244))
    draw = ImageDraw.Draw(image)
    draw.rectangle((12, 12, 307, 147), outline=(15, 118, 110), width=3)
    draw.ellipse((40, 40, 120, 120), outline=(180, 83, 9), width=4)
    draw.line((130, 80, 270, 80), fill=(15, 118, 110), width=4)
    draw.rectangle((220, 50, 280, 110), outline=(30, 64, 175), width=3)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def make_digital_pdf(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    font_file = _font_file()
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    fontname = "helv"
    if font_file:
        page.insert_font(fontname="bengali", fontfile=font_file)
        fontname = "bengali"
    lines = SAMPLE_TEXT.strip().splitlines()
    y = 60
    figure_y = None
    for line in lines:
        page.insert_text((50, y), line, fontname=fontname, fontsize=12, color=(0.05, 0.05, 0.05))
        if line.startswith("২."):
            figure_y = y + 12
        y += 26
    if figure_y is not None:
        # Keep the figure below the text block so line order stays simple for extraction.
        page.insert_image(fitz.Rect(50, 700, 370, 860 - 180 + 150), stream=_figure_png())
    doc.set_metadata({"title": "Examing Sample Digital MCQ", "author": "Examing"})
    doc.save(target)
    doc.close()
    return target


def make_scanned_pdf(target: Path, source_digital: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(source_digital) as source:
        page = source[0]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        image_bytes = pixmap.tobytes("jpg", jpg_quality=72)
        width, height = page.rect.width, page.rect.height
    doc = fitz.open()
    new_page = doc.new_page(width=width, height=height)
    new_page.insert_image(new_page.rect, stream=image_bytes)
    doc.set_metadata({"title": "Examing Sample Scanned MCQ", "author": "Examing"})
    doc.save(target)
    doc.close()
    return target


def make_samples(out_dir: Path = OUT_DIR) -> dict[str, Path]:
    digital = make_digital_pdf(out_dir / "sample-digital-mcq.pdf")
    scanned = make_scanned_pdf(out_dir / "sample-scanned-mcq.pdf", digital)
    return {"digital": digital, "scanned": scanned}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT_DIR
    samples = make_samples(out)
    for name, path in samples.items():
        print(f"{name}: {path} ({path.stat().st_size} bytes)")
