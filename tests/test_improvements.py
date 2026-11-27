"""Regression tests for the accuracy and feature upgrades."""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pymupdf
import pytest

from backend import config, profile_matcher
from backend.evidence_validator import (
    locate_excerpt,
    match_excerpt_on_page,
    validate_deadline_item,
    validate_extracted_item,
)
from backend.notice_processor import evaluate_eligibility_personalisation, process_notice

P = {"college": "ABC", "course": "B.Tech", "branch": "CSE", "academic_year": "1st year"}


def _elig(text: str, profile: dict, ai: str = "unknown") -> str:
    return evaluate_eligibility_personalisation(
        {"text": text, "excerpt": "", "status": "verified", "applies_to_student": ai}, profile
    )


# ---------------------------------------------------------------- matcher bugs
def test_roman_year_is_not_confused_with_first_year() -> None:
    assert _elig("Only II year students may apply.", P, "no") == "no"
    assert profile_matcher.detect_years("II year") == {2}
    assert profile_matcher.detect_years("III Year B.Tech") == {3}


def test_common_words_do_not_trigger_courses_or_branches() -> None:
    assert profile_matcher.detect_courses("Forms will be submitted to the office") == set()
    assert profile_matcher.detect_branches("Fill the form and submit it, then wait") == set()
    assert profile_matcher.detect_branches("Open to IT and CSE students") == {"it", "cse"}
    it_student = {**P, "branch": "IT", "academic_year": ""}
    assert _elig("Submit it, then collect receipt. Open to CSE students only.", it_student) == "no"


def test_be_word_no_longer_matches_btech() -> None:
    mca_notice = "This scheme will be open for MCA students"
    assert _elig(mca_notice, {**P, "academic_year": ""}) == "no"


def test_all_students_and_reasons() -> None:
    assert _elig("Open to all students of the institute.", P) == "yes"
    applies, reason = profile_matcher.evaluate("Minimum 75% attendance required for B.Tech", P)
    assert applies == "unknown" and "profile" in reason.lower()


def test_semester_maps_to_year() -> None:
    assert profile_matcher.detect_years("students of 5th semester") == {3}
    assert profile_matcher.detect_years("Sem VII") == {4}


# ---------------------------------------------------------------- evidence
def test_changed_digit_never_fuzzy_matches() -> None:
    pages = {1: "The last date for fee payment is 18/12/2026 at the accounts office."}
    item = {
        "text": "Fee deadline", "source_page": 1, "status": "verified", "date": "2026-12-10",
        "excerpt": "The last date for fee payment is 10/12/2026 at the accounts office.",
    }
    out = validate_deadline_item(item, pages)
    assert out["status"] == "needs_check" and out["date"] is None


def test_fuzzy_still_tolerates_letter_typos() -> None:
    pages = {1: "The last date for fee payment is 18/12/2026 at the accounts office."}
    ok, kind = match_excerpt_on_page("The last date for fee paymnet is 18/12/2026 at the accounts ofice.", 1, pages)
    assert ok and kind == "fuzzy"


def test_wrong_page_citation_is_auto_corrected() -> None:
    pages = {1: "Cover page of the circular.", 2: "Students must submit the Aadhaar card copy."}
    page, kind = locate_excerpt("Students must submit the Aadhaar card copy.", 1, pages)
    assert (page, kind) == (2, "relocated")
    out = validate_extracted_item(
        {"text": "Aadhaar", "source_page": 1, "excerpt": "Students must submit the Aadhaar card copy.",
         "status": "verified"}, pages,
    )
    assert out["status"] == "verified" and out["source_page"] == 2


def test_vision_page_numbers_need_second_engine() -> None:
    pages = {1: "Fee of Rs 500 must be paid by 10/12/2026 at the counter."}
    methods = {1: "gemini_vision"}
    item = {"text": "Pay fee", "source_page": 1, "status": "verified",
            "excerpt": "Fee of Rs 500 must be paid by 10/12/2026 at the counter."}
    # No independent OCR text -> numbers can't be trusted
    assert validate_extracted_item(item, pages, page_methods=methods)["status"] == "needs_check"
    # Tesseract agrees -> verified
    alt = {1: "Fee of Rs 500 must be paid by 10/12/2026 at the countcr."}
    assert validate_extracted_item(item, pages, page_methods=methods, alt_pages=alt)["status"] == "verified"
    # Plain words without digits are fine on vision pages
    plain = {"text": "Bring ID", "source_page": 1, "status": "verified", "excerpt": "must be paid by"}
    pages2 = {1: "Students must bring their college identity card to the hall."}
    plain["excerpt"] = "Students must bring their college identity card"
    assert validate_extracted_item(plain, pages2, page_methods=methods)["status"] == "verified"


# ---------------------------------------------------------------- pipeline
def _pdf(text: str, pages: int = 1) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 540, 750), text if i == pages - 1 else "Cover page. " * 10)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_repair_pass_fixes_a_bad_quote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "db.sqlite")
    pdf = _pdf("Submit the hostel form at the warden office before 05/01/2027.")
    analysis = {
        "title": "Hostel notice", "summary": "Submit form.", "notice_type": "hostel",
        "deadlines": [], "eligibility": [], "instructions": [], "tasks": [],
        "required_documents": [
            {"text": "Hostel form", "source_page": 1, "status": "verified",
             "excerpt": "Please hand over the hostel application to the warden"}  # paraphrased -> fails
        ],
    }
    repair = {"items": [{"ref": "required_documents:0", "source_page": 1,
                         "excerpt": "Submit the hostel form at the warden office"}]}
    client = MagicMock()
    client.models.generate_content.side_effect = [
        SimpleNamespace(text=json.dumps(analysis)),
        SimpleNamespace(text=json.dumps(repair)),
    ]
    out = process_notice(pdf, {}, db_path=tmp_path / "db.sqlite", gemini_client=client)
    doc = out["required_documents"][0]
    assert doc["status"] == "verified" and doc["match_type"] == "repaired"
    assert out["meta"]["citations_repaired"] == 1


def test_progress_callback_and_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    pdf = _pdf("Exam registration closes on 15/01/2027 for all students.")
    analysis = {"title": "Exam", "summary": "Register.", "deadlines": [], "eligibility": [],
                "required_documents": [], "instructions": [], "tasks": []}
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=json.dumps(analysis))
    steps: list[float] = []
    db = tmp_path / "db.sqlite"
    process_notice(pdf, {}, db_path=db, gemini_client=client, progress=lambda s, f: steps.append(f))
    assert steps == sorted(steps) and steps[-1] == 1.0
    n = client.models.generate_content.call_count
    process_notice(pdf, {}, db_path=db, gemini_client=client)
    assert client.models.generate_content.call_count == n  # cached
    process_notice(pdf, {}, db_path=db, gemini_client=client, force_refresh=True)
    assert client.models.generate_content.call_count > n


# ---------------------------------------------------------------- real OCR
def _scanned_pdf(text_lines: list[str], rotate: int = 0) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1700, 2200), (235, 235, 228))  # greyish "photocopy" background
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 42)
    except OSError:
        font = ImageFont.load_default()
    y = 200
    for line in text_lines:
        draw.text((150, y), line, fill=(70, 70, 70), font=font)  # faint ink
        y += 80
    if rotate:
        img = img.rotate(rotate, expand=True)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=img.width * 72 / 200, height=img.height * 72 / 200)
    page.insert_image(page.rect, stream=buf.getvalue())
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.mark.skipif(not Path(config.TESSERACT_CMD).is_file(), reason="Tesseract not installed")
def test_real_scanned_page_ocr_and_rotation() -> None:
    from backend.pdf_extractor import extract_pdf_pages

    lines = ["NOTICE: SCHOLARSHIP 2026", "Last date to apply is 10/12/2026.",
             "Submit the income certificate at the Academic Section."]
    upright = extract_pdf_pages(_scanned_pdf(lines))
    assert upright.page_methods[1] == "tesseract"
    assert "10/12/2026" in upright.pages[1]

    sideways = extract_pdf_pages(_scanned_pdf(lines, rotate=90))
    assert "10/12/2026" in sideways.pages[1] or "Academic" in sideways.pages[1]


def test_vision_fallback_when_tesseract_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import pdf_extractor

    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(config, "TESSERACT_CMD", "/nonexistent/tesseract")
    monkeypatch.setattr("shutil.which", lambda *_a, **_k: None)
    pdf = _scanned_pdf(["Library will remain closed on 26/01/2027."])
    ex = pdf_extractor.extract_pdf_pages(pdf, allow_vision_fallback=True)
    assert ex.vision_candidates == [1] and ex.page_images[1][:4] == b"\x89PNG"
    assert ex.ocr_available is False
    with pytest.raises(Exception):
        pdf_extractor.extract_pdf_pages(pdf, allow_vision_fallback=False)
