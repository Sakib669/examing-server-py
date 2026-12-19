"""Verify the local PDF prep engine on generated sample PDFs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.pdf_engine import extract_figures, extract_questions, inspect_pdf, render_page_webp  # noqa: E402
from app.schemas import ImportPaperIn  # noqa: E402
from scripts.make_sample_pdfs import make_samples  # noqa: E402

passed = 0


def check(name: str, condition: object, detail: object = "") -> None:
    global passed
    if not condition:
        print(f"FAIL: {name}", detail)
        raise SystemExit(1)
    passed += 1
    print(f"ok {passed} - {name}")


def main() -> None:
    base = ROOT / "local-pdfs"
    samples = make_samples(base)
    digital = samples["digital"]
    scanned = samples["scanned"]
    out_dir = base / "engine-check"
    out_dir.mkdir(parents=True, exist_ok=True)

    check("sample PDFs exist", digital.stat().st_size > 1000 and scanned.stat().st_size > 1000)

    digital_info = inspect_pdf(digital)
    check(
        "digital PDF inspect finds text page",
        digital_info["pageCount"] == 1
        and digital_info["textPages"] == 1
        and digital_info["isScanned"] is False
        and digital_info["pages"][0]["textLength"] > 50,
        digital_info,
    )
    scanned_info = inspect_pdf(scanned)
    check(
        "scanned PDF inspect detects image-only page",
        scanned_info["pageCount"] == 1
        and scanned_info["textPages"] == 0
        and scanned_info["isScanned"] is True
        and scanned_info["pages"][0]["likelyScanned"] is True,
        scanned_info,
    )

    extraction = extract_questions(digital)
    questions = extraction["questions"]
    check(
        "Bengali MCQ extraction finds 3 questions with 4 options each",
        len(questions) == 3
        and all(len(q["options"]) == 4 for q in questions)
        and [q["questionNo"] for q in questions] == [1, 2, 3],
        extraction,
    )
    check(
        "answer keys parsed from উত্তর lines",
        [q["correctKey"] for q in questions] == ["ক", "ঘ", "খ"],
        [q["correctKey"] for q in questions],
    )
    check(
        "option keys and texts parsed",
        [o["key"] for o in questions[0]["options"]] == ["ক", "খ", "গ", "ঘ"]
        and questions[0]["options"][0]["text"] == "ঢাকা"
        and "চিত্র" in questions[1]["bodyText"],
        questions[0],
    )

    scanned_extraction = extract_questions(scanned)
    check(
        "scanned PDF yields no questions and a scanned-page warning",
        scanned_extraction["questions"] == []
        and any("scanned" in w.lower() for w in scanned_extraction["warnings"]),
        scanned_extraction,
    )

    rendered = render_page_webp(digital, 0, out_dir / "page-1.webp", max_width=800)
    with Image.open(rendered["path"]) as rendered_image:
        check(
            "render_page_webp writes a WebP no wider than max_width",
            rendered_image.format == "WEBP"
            and 0 < rendered_image.width <= 800
            and rendered_image.height > 0
            and rendered["bytes"] > 500,
            rendered,
        )

    figures = extract_figures(digital, out_dir / "figures")
    embedded = [f for f in figures if f["kind"] == "embedded"]
    check(
        "extract_figures writes embedded image and page render as WebP",
        len(embedded) >= 1
        and any(f["kind"] == "page" for f in figures)
        and all(Path(f["path"]).exists() and f["path"].endswith(".webp") for f in figures),
        figures,
    )
    with Image.open(embedded[0]["path"]) as embedded_image:
        check(
            "extracted figure is readable WebP",
            embedded_image.format == "WEBP" and embedded_image.width <= 1400,
        )

    cli = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "extract_pdf.py"),
            str(digital),
            "--out",
            str(out_dir / "cli"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(cli.stdout)
    validated = ImportPaperIn.model_validate(payload)
    check(
        "CLI prints import payload accepted by ImportPaperIn schema",
        len(validated.sectionGroups) == 1
        and len(validated.sectionGroups[0].sections[0].questions) == 3
        and len(validated.idempotencyKey) >= 8,
        cli.stdout[:400],
    )
    check(
        "CLI writes extracted figures to disk",
        len(list((out_dir / "cli").rglob("*.webp"))) >= 1,
    )
    print(f"\nAll {passed} PDF engine checks passed.")


if __name__ == "__main__":
    main()
