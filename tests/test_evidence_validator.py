"""Tests for source evidence matching, normalisation, and strict Indian date rules."""

from __future__ import annotations

from backend.evidence_validator import (
    extract_dates_from_text,
    match_excerpt_on_page,
    normalize_text,
    parse_explicit_date,
    validate_deadline_item,
    validate_extracted_item,
)


def test_exact_excerpt_on_correct_page() -> None:
    pages = {1: "Applications are invited from second-year B.Tech IT students."}
    matched, kind = match_excerpt_on_page(
        "Applications are invited from second-year B.Tech IT students.",
        1,
        pages,
    )
    assert matched is True
    assert kind == "exact"


def test_excerpt_on_wrong_page_is_rejected() -> None:
    pages = {
        1: "General header information.",
        2: "Applications are invited from second-year B.Tech IT students.",
    }
    matched, kind = match_excerpt_on_page(
        "Applications are invited from second-year B.Tech IT students.",
        1,
        pages,
    )
    assert matched is False
    assert kind == "not_found"


def test_invalid_page_numbers_rejected() -> None:
    pages = {1: "Valid text on page one."}
    for bad_page in (None, 0, -1, 2, True):
        matched, kind = match_excerpt_on_page("Valid text on page one.", bad_page, pages)  # type: ignore[arg-type]
        assert matched is False
        assert kind == "invalid_page"


def test_missing_or_tiny_excerpt_rejected() -> None:
    pages = {1: "Submit the form before Friday."}
    for bad_excerpt in ("", None, "   ", "the"):
        matched, _ = match_excerpt_on_page(bad_excerpt, 1, pages)
        assert matched is False


def test_normalisation_handles_whitespace_unicode_quotes_dashes_ligatures_and_linebreaks() -> None:
    page_text = (
        "“Students\u00a0of   B.Tech\u2013IT” must submit their\n"
        "o\ufb03cial appli-\ncation form and second-\nyear mark sheet."
    )
    pages = {1: page_text}

    excerpt = '"Students of B.Tech-IT" must submit their official application form and second-year mark sheet.'
    matched, kind = match_excerpt_on_page(excerpt, 1, pages)
    assert matched is True
    assert kind == "exact"

    # Also verify NFKC normalisation directly
    assert normalize_text("Ｆｅｅ  \u2014  2026") == "fee - 2026"


def test_conservative_fuzzy_match_succeeds_for_minor_pdf_artifacts() -> None:
    pages = {
        1: "All eligible students must upload their bonafide certificate on the student portal before deadline."
    }
    excerpt = "All eligible students must upload their bonafide certificate on the student portall before deadline."
    matched, kind = match_excerpt_on_page(excerpt, 1, pages)
    assert matched is True
    assert kind == "fuzzy"


def test_fuzzy_match_rejects_unsupported_or_short_claims() -> None:
    pages = {1: "Only final-year B.Tech CSE students are eligible for placement registration."}
    unsupported = "All first-year MBA students are eligible for hostel fee waiver."
    matched, _ = match_excerpt_on_page(unsupported, 1, pages)
    assert matched is False

    # Short fragments cannot fuzzy-match
    matched_short, _ = match_excerpt_on_page("placement regz", 1, pages)
    assert matched_short is False


def test_unsupported_claim_never_marked_verified() -> None:
    pages = {1: "Submit library books before semester end."}
    item = {
        "text": "Submit scholarship income certificate.",
        "source_page": 1,
        "excerpt": "Submit scholarship income certificate.",
        "status": "verified",
    }
    validated = validate_extracted_item(item, pages)
    assert validated["status"] == "needs_check"


def test_indian_day_first_date_parsing_and_validation() -> None:
    assert parse_explicit_date("10/12/2026") == "2026-12-10"
    assert parse_explicit_date("10-12-2026") == "2026-12-10"
    assert parse_explicit_date("10.12.2026") == "2026-12-10"
    assert parse_explicit_date("10 December 2026") == "2026-12-10"
    assert extract_dates_from_text("Last date is 10/12/2026 for all.") == ["2026-12-10"]


def test_deadline_with_indian_date_verified() -> None:
    pages = {1: "The last date for submission of applications is 10/12/2026."}
    item = {
        "text": "Application submission deadline",
        "source_page": 1,
        "excerpt": "The last date for submission of applications is 10/12/2026.",
        "status": "verified",
        "date": "2026-12-10",
    }
    validated = validate_deadline_item(item, pages)
    assert validated["date"] == "2026-12-10"
    assert validated["status"] == "verified"


def test_deadline_rejects_us_misinterpretation_of_indian_date() -> None:
    pages = {1: "The last date for submission of applications is 10/12/2026."}
    item = {
        "text": "Application submission deadline",
        "source_page": 1,
        "excerpt": "The last date for submission of applications is 10/12/2026.",
        "status": "verified",
        "date": "2026-10-12",  # Wrong US month-first interpretation
    }
    validated = validate_deadline_item(item, pages)
    assert validated["date"] is None
    assert validated["status"] == "needs_check"


def test_deadline_without_year_or_ambiguous_or_invalid_date() -> None:
    pages = {
        1: (
            "Submit form by 10 December. "
            "Verify fees by 10/12/26. "
            "Invalid date 31/02/2026."
        )
    }

    no_year = validate_deadline_item(
        {
            "text": "Form submission",
            "source_page": 1,
            "excerpt": "Submit form by 10 December.",
            "status": "verified",
            "date": "2026-12-10",  # Fabricated year!
        },
        pages,
    )
    assert no_year["date"] is None
    assert no_year["status"] == "needs_check"

    two_digit_year = validate_deadline_item(
        {
            "text": "Fee verification",
            "source_page": 1,
            "excerpt": "Verify fees by 10/12/26.",
            "status": "verified",
            "date": None,
        },
        pages,
    )
    assert two_digit_year["date"] is None
    assert two_digit_year["status"] == "needs_check"

    nonexistent_date = validate_deadline_item(
        {
            "text": "Invalid date",
            "source_page": 1,
            "excerpt": "Invalid date 31/02/2026.",
            "status": "verified",
            "date": "2026-02-31",
        },
        pages,
    )
    assert nonexistent_date["date"] is None
    assert nonexistent_date["status"] == "needs_check"

def _ocr_records(text: str, confidence: float) -> list[tuple[str, float]]:
    """Build OCR word-confidence records for a test page."""
    return [(word, confidence) for word in text.split()]


def test_native_pdf_evidence_does_not_require_ocr_confidence() -> None:
    excerpt = "Students must submit the application form."
    pages = {1: excerpt}

    validated = validate_extracted_item(
        {
            "text": "Submit the application form",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
        },
        pages,
        page_methods={1: "pymupdf"},
    )

    assert validated["status"] == "verified"


def test_low_ocr_page_confidence_marks_evidence_needs_check() -> None:
    excerpt = "Students must submit the application form."
    pages = {1: excerpt}

    validated = validate_extracted_item(
        {
            "text": "Submit the application form",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 75.0},
        word_confidence_records={1: _ocr_records(excerpt, 95.0)},
    )

    assert validated["status"] == "needs_check"


def test_high_ocr_confidence_allows_evidence_verification() -> None:
    excerpt = "Students must submit the application form."
    pages = {1: excerpt}

    validated = validate_extracted_item(
        {
            "text": "Submit the application form",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 90.0},
        word_confidence_records={1: _ocr_records(excerpt, 95.0)},
    )

    assert validated["status"] == "verified"


def test_low_ocr_word_confidence_marks_evidence_needs_check() -> None:
    excerpt = "Students must submit the application form."
    pages = {1: excerpt}
    records = _ocr_records(excerpt, 95.0)
    records[2] = ("submit", 60.0)

    validated = validate_extracted_item(
        {
            "text": "Submit the application form",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 90.0},
        word_confidence_records={1: records},
    )

    assert validated["status"] == "needs_check"


def test_missing_ocr_word_confidence_marks_evidence_needs_check() -> None:
    excerpt = "Students must submit the application form."
    pages = {1: excerpt}

    validated = validate_extracted_item(
        {
            "text": "Submit the application form",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 90.0},
        word_confidence_records={1: []},
    )

    assert validated["status"] == "needs_check"


def test_low_date_token_confidence_rejects_deadline_date() -> None:
    excerpt = "Submit the application form by 10/12/2026."
    pages = {1: excerpt}
    records = _ocr_records(excerpt, 95.0)
    records[-1] = ("10/12/2026.", 80.0)

    validated = validate_deadline_item(
        {
            "text": "Application submission deadline",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
            "date": "2026-12-10",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 90.0},
        word_confidence_records={1: records},
    )

    assert validated["date"] is None
    assert validated["status"] == "needs_check"


def test_high_date_token_confidence_allows_deadline_date() -> None:
    excerpt = "Submit the application form by 10/12/2026."
    pages = {1: excerpt}

    validated = validate_deadline_item(
        {
            "text": "Application submission deadline",
            "source_page": 1,
            "excerpt": excerpt,
            "status": "verified",
            "date": "2026-12-10",
        },
        pages,
        page_methods={1: "tesseract"},
        page_confidences={1: 90.0},
        word_confidence_records={1: _ocr_records(excerpt, 95.0)},
    )

    assert validated["date"] == "2026-12-10"
    assert validated["status"] == "verified"
