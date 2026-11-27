"""Root-level Streamlit integration adapter for the NIRDESH AI backend.

This module is the sole public contract imported by the Streamlit frontend.
The original six functions keep their exact signatures (new keyword arguments
are optional), so an existing frontend keeps working unchanged.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from backend import config, database, notice_processor
from backend.pdf_extractor import render_page_with_highlight
from backend.schemas import AnalysisError, NotConnectedError, normalize_profile

__all__ = [
    "NotConnectedError",
    "AnalysisError",
    # original contract
    "analyse_notice",
    "get_history",
    "get_notice",
    "save_task_status",
    "save_profile",
    "load_profile",
    # new
    "ask_notice",
    "get_chat_history",
    "clear_chat_history",
    "delete_notice",
    "get_notice_pdf",
    "get_page_preview",
    "get_upcoming_deadlines",
    "export_calendar_ics",
    "get_system_status",
]


# ---------------------------------------------------------------------------
# Original contract
# ---------------------------------------------------------------------------
def analyse_notice(
    pdf_bytes: bytes,
    student_profile: dict,
    *,
    filename: str = "",
    force_refresh: bool = False,
    progress: Callable[[str, float], None] | None = None,
) -> dict:
    """Analyse a notice PDF against a student profile and persist the result.

    Optional keyword arguments:
        filename: original file name, shown in history.
        force_refresh: ignore the saved result and analyse again.
        progress: callback ``progress(step_label, fraction_0_to_1)`` for live UI updates.
    """
    if student_profile is None:
        student_profile = {}
    if not isinstance(student_profile, dict):
        raise AnalysisError("Student profile must be a dictionary.")
    try:
        normalized_profile = normalize_profile(student_profile)
        return notice_processor.process_notice(
            pdf_bytes,
            normalized_profile,
            filename=filename,
            force_refresh=force_refresh,
            progress=progress,
        )
    except AnalysisError:
        raise
    except ValueError as exc:
        raise AnalysisError(str(exc)) from exc
    except Exception as exc:
        raise AnalysisError("Notice analysis failed due to an unexpected error.") from exc


def get_history() -> list:
    """Return a list of previously analysed notice summaries from SQLite."""
    return database.get_history()


def get_notice(notice_id: str) -> dict:
    """Retrieve a complete previously analysed notice (``{}`` if missing)."""
    return database.get_notice(notice_id)


def save_task_status(notice_id: str, task_id: str, completed: bool) -> bool:
    """Persist the boolean completion status for a task belonging to a notice."""
    return database.save_task_status(notice_id, task_id, completed)


def save_profile(profile: dict) -> bool:
    """Save the 4-field student profile dictionary to SQLite."""
    return database.save_profile(profile)


def load_profile() -> dict:
    """Load the saved student profile dictionary, or ``{}`` if none exists."""
    return database.load_profile()


# ---------------------------------------------------------------------------
# New features
# ---------------------------------------------------------------------------
def _notice_pages(notice_id: str) -> dict[int, str]:
    from backend.pdf_extractor import extract_pdf_pages

    pdf = database.get_pdf(notice_id)
    if not pdf:
        raise AnalysisError("The original PDF for this notice is not stored. Please upload it again.")
    return extract_pdf_pages(pdf, allow_vision_fallback=True).pages


_PAGE_CACHE: dict[str, dict[int, str]] = {}


def ask_notice(notice_id: str, question: str) -> dict:
    """Answer a question about a saved notice, grounded and evidence-checked.

    Returns ``{"answer", "found_in_notice", "source_page", "excerpt", "status"}``.
    """
    from backend.evidence_validator import validate_extracted_item
    from backend.gemini_service import answer_question

    if not database.get_notice(notice_id):
        raise AnalysisError("Notice not found.")
    if notice_id not in _PAGE_CACHE:
        _PAGE_CACHE[notice_id] = _notice_pages(notice_id)
    pages = _PAGE_CACHE[notice_id]
    history = [{"role": m["role"], "content": m.get("answer") or m.get("question", "")}
               for m in database.get_qa(notice_id)]
    ans = answer_question(pages, question, database.load_profile(), history)
    status = "neutral"
    if ans.found_in_notice and ans.excerpt:
        checked = validate_extracted_item(
            {"text": ans.answer, "source_page": ans.source_page, "excerpt": ans.excerpt, "status": "verified"},
            pages,
        )
        status, page = checked["status"], checked["source_page"]
    else:
        page = ans.source_page
    result = {
        "answer": ans.answer,
        "found_in_notice": ans.found_in_notice,
        "source_page": page,
        "excerpt": ans.excerpt,
        "status": status,
    }
    database.log_qa(notice_id, "user", {"question": question})
    database.log_qa(notice_id, "assistant", result)
    return result


def get_chat_history(notice_id: str) -> list:
    return database.get_qa(notice_id)


def clear_chat_history(notice_id: str) -> None:
    database.clear_qa(notice_id)


def delete_notice(notice_id: str) -> bool:
    _PAGE_CACHE.pop(notice_id, None)
    return database.delete_notice(notice_id)


def get_notice_pdf(notice_id: str) -> bytes | None:
    return database.get_pdf(notice_id)


def get_page_preview(notice_id: str, page: int, excerpt: str = "") -> bytes | None:
    """PNG of a notice page with the supporting excerpt highlighted."""
    pdf = database.get_pdf(notice_id)
    if not pdf or not page:
        return None
    return render_page_with_highlight(pdf, int(page), excerpt)


def get_upcoming_deadlines(include_past: bool = False) -> list:
    rows = database.get_all_deadlines()
    today = date.today().isoformat()
    for r in rows:
        r["days_left"] = (date.fromisoformat(r["date"]) - date.today()).days
    return rows if include_past else [r for r in rows if r["date"] >= today]


def _ics_escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def export_calendar_ics(notice_id: str | None = None) -> str:
    """iCalendar text with one all-day event (+1-day reminder) per dated deadline."""
    rows = database.get_all_deadlines()
    if notice_id:
        rows = [r for r in rows if r["notice_id"] == notice_id]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NIRDESH AI//Notices//EN", "CALSCALE:GREGORIAN"]
    for r in rows:
        d = date.fromisoformat(r["date"])
        uid = hashlib.sha1(f"{r['notice_id']}{r['date']}{r['text']}".encode()).hexdigest()
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}@nirdesh.ai",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(r['text'][:120])}",
            f"DESCRIPTION:{_ics_escape('From notice: ' + r['notice_title'])}",
            "BEGIN:VALARM",
            "TRIGGER:-P1D",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_ics_escape('Due tomorrow: ' + r['text'][:80])}",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def get_system_status() -> dict:
    """What is configured, for the settings / health panel in the UI."""
    import shutil
    from pathlib import Path

    tesseract = Path(config.TESSERACT_CMD).is_file() or bool(shutil.which(config.TESSERACT_CMD))
    return {
        "ai_configured": config.is_ai_configured(),
        "models": config.get_gemini_models(),
        "tesseract_available": tesseract,
        "vision_fallback": config.VISION_FALLBACK_ENABLED,
        "repair_pass": config.REPAIR_PASS_ENABLED,
        "cache": config.RESULT_CACHE_ENABLED,
        "ocr_languages": config.OCR_LANGUAGES,
    }
