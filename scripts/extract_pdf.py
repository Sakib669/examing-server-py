"""Extract a draft import payload from a local PDF.

Usage:
    uv run python scripts/extract_pdf.py local-pdfs/sample-digital-mcq.pdf --out local-pdfs/extracted
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.pdf_engine import extract_figures, extract_questions, inspect_pdf  # noqa: E402


def build_draft(
    pdf_path: Path,
    *,
    institution_slug: str,
    subject_slug: str,
    session_label: str,
    unit_or_group: str,
    duration: int,
) -> tuple[dict, dict]:
    inspection = inspect_pdf(pdf_path)
    extraction = extract_questions(pdf_path)
    questions = extraction["questions"]
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:16]
    payload = {
        "idempotencyKey": f"pdf-{digest}",
        "institutionSlug": institution_slug,
        "unitOrGroup": unit_or_group,
        "sessionLabel": session_label,
        "shiftLabel": "Main",
        "examStage": "MAIN_MCQ",
        "targetGroups": ["SCIENCE"],
        "language": "BN",
        "mcqDurationMinutes": duration,
        "totalPrintedQuestions": max(len(questions), 1),
        "maxAnswerableQuestions": max(len(questions), 1),
        "totalMcqMarks": max(len(questions), 1),
        "overallPassMark": None,
        "hasWrittenPartSkipped": False,
        "sourceNoteBn": f"Extracted from {pdf_path.name}",
        "sectionGroups": [
            {
                "titleBn": "এমসিকিউ",
                "applicantStream": None,
                "ruleType": "MANDATORY",
                "pickCount": None,
                "sections": [
                    {
                        "subjectSlug": subject_slug,
                        "titleBn": "সংগৃহীত প্রশ্ন",
                        "questionCount": len(questions),
                        "maxAnswerableCount": len(questions),
                        "marksPerQuestion": 1,
                        "negativeMark": 0.25,
                        "passMark": None,
                        "questions": questions,
                    }
                ],
            }
        ],
    }
    meta = {"inspection": inspection, "warnings": extraction["warnings"]}
    return payload, meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--out", default=str(ROOT / "local-pdfs" / "extracted"))
    parser.add_argument("--institution", default="du")
    parser.add_argument("--subject", default="physics")
    parser.add_argument("--session", default="2024-25")
    parser.add_argument("--unit", default="Unit A")
    parser.add_argument("--duration", type=int, default=45)
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    payload, meta = build_draft(
        pdf_path,
        institution_slug=args.institution,
        subject_slug=args.subject,
        session_label=args.session,
        unit_or_group=args.unit,
        duration=args.duration,
    )
    figures = extract_figures(pdf_path, out_dir / f"{pdf_path.stem}-figures")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(
        json.dumps(
            {
                "pdf": str(pdf_path),
                "warnings": meta["warnings"],
                "figures": [figure["path"] for figure in figures],
                "inspection": meta["inspection"]["pageCount"] and {
                    "pageCount": meta["inspection"]["pageCount"],
                    "isScanned": meta["inspection"]["isScanned"],
                },
            },
            ensure_ascii=False,
        ),
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
