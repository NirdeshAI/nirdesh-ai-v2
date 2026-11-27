"""End-to-end notice processing, personalisation, task generation, and persistence.

Pipeline
--------
1. **Cache** - identical PDF + profile returns the saved result instantly (no AI cost).
2. **Extract** - native text, improved Tesseract OCR, then Gemini Vision for pages
   that are still unreadable (Tesseract kept as an independent cross-check).
3. **Analyse** - Gemini structured output with an automatic model fallback chain.
4. **Validate** - every excerpt must be found in the PDF; wrong page numbers are
   auto-corrected; numbers must match exactly; OCR confidence rules apply.
5. **Repair** - items whose quote could not be found get one targeted re-citation
   attempt, and are re-validated with the same strict rules.
6. **Personalise** - word-boundary-safe matching of course/year/branch, with a
   plain-language reason for every eligibility decision.
7. **Persist** - SQLite (analysis, tasks, original PDF for evidence previews).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend import config, database, profile_matcher
from backend.evidence_validator import (
    parse_explicit_date,
    validate_deadline_item,
    validate_extracted_item,
)
from backend.gemini_service import (
    analyse_with_gemini_meta,
    repair_citations,
    transcribe_page_images,
)
from backend.pdf_extractor import extract_pdf_pages
from backend.schemas import AnalysisError, NoticeOutput, normalize_profile

log = logging.getLogger(__name__)
ProgressFn = Callable[[str, float], None]

_MATCHED = {"exact", "fuzzy", "relocated"}


def _noop(_: str, __: float) -> None:
    return None


def generate_notice_id(pdf_bytes: bytes, student_profile: dict[str, Any] | None) -> str:
    """Generate a deterministic SHA-256 notice ID from PDF bytes and profile."""
    normalized = normalize_profile(student_profile)
    profile_serialised = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    digest = hashlib.sha256()
    digest.update(pdf_bytes)
    digest.update(b"\n--NIRDESH-PROFILE--\n")
    digest.update(profile_serialised)
    return digest.hexdigest()


def evaluate_eligibility_personalisation(item: dict[str, Any], student_profile: dict[str, str]) -> str:
    """Backward-compatible wrapper: return only 'yes' / 'no' / 'unknown'."""
    return evaluate_eligibility_with_reason(item, student_profile)[0]


def evaluate_eligibility_with_reason(item: dict[str, Any], student_profile: dict[str, str]) -> tuple[str, str]:
    profile = normalize_profile(student_profile)
    combined = f"{item.get('text', '')} {item.get('excerpt', '')}".strip()
    return profile_matcher.evaluate(
        combined,
        profile,
        ai_choice=str(item.get("applies_to_student") or "unknown"),
        item_status=str(item.get("status") or "needs_check"),
    )


def _generate_task_id(norm_task_text: str, source_page: int | None, deadline: str | None, seen_ids: set[str]) -> str:
    """Create a stable deterministic task ID within a notice."""
    payload = f"{norm_task_text}|{source_page or ''}|{deadline or ''}".encode("utf-8")
    base = f"task_{hashlib.sha256(payload).hexdigest()[:12]}"
    candidate, suffix = base, 2
    while candidate in seen_ids:
        candidate = f"{base}_{suffix}"
        suffix += 1
    seen_ids.add(candidate)
    return candidate


def _apply_vision(extracted, client: Any | None, progress: ProgressFn) -> list[int]:
    """Replace weak OCR pages with Gemini Vision transcriptions; keep OCR as cross-check."""
    if not extracted.vision_candidates:
        return []
    progress("Reading scanned pages with AI vision", 0.25)
    try:
        transcripts = transcribe_page_images(extracted.page_images, client=client)
    except AnalysisError as exc:
        log.warning("Vision fallback unavailable: %s", exc)
        transcripts = {}
    used: list[int] = []
    for page_num, text in transcripts.items():
        if len(re.sub(r"\s+", "", text)) < 5:
            continue
        if extracted.page_methods.get(page_num) == "tesseract":
            extracted.alt_pages[page_num] = extracted.pages[page_num]
        extracted.pages[page_num] = text
        extracted.page_methods[page_num] = "gemini_vision"
        extracted.page_confidences[page_num] = None
        used.append(page_num)
    extracted.page_images.clear()  # free memory
    if sum(len(re.sub(r"\s+", "", t)) for t in extracted.pages.values()) < 5:
        raise AnalysisError(
            "No usable text could be extracted from this PDF, even after OCR. "
            "Please upload a clearer or text-based PDF."
        )
    return used


def process_notice(
    pdf_bytes: bytes,
    student_profile: dict[str, Any] | None,
    *,
    db_path: Path | str | None = None,
    gemini_client: Any | None = None,
    filename: str = "",
    force_refresh: bool = False,
    progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """Run the full NIRDESH AI notice analysis pipeline and persist to SQLite."""
    progress = progress or _noop
    started = time.monotonic()
    normalized_profile = normalize_profile(student_profile)

    if not isinstance(pdf_bytes, (bytes, bytearray, memoryview)) or not bytes(pdf_bytes):
        extract_pdf_pages(pdf_bytes)  # raises the standard friendly error
    notice_id = generate_notice_id(bytes(pdf_bytes), normalized_profile)

    # 1. Cache -------------------------------------------------------------
    if config.RESULT_CACHE_ENABLED and not force_refresh:
        cached = database.get_notice(notice_id, db_path=db_path)
        if cached:
            progress("Loaded from your saved notices", 1.0)
            cached.setdefault("meta", {})["from_cache"] = True
            return cached

    # 2. Extract -----------------------------------------------------------
    progress("Reading the PDF", 0.08)
    allow_vision = config.VISION_FALLBACK_ENABLED and (gemini_client is not None or config.is_ai_configured())
    extracted = extract_pdf_pages(pdf_bytes, allow_vision_fallback=allow_vision)
    vision_pages = _apply_vision(extracted, gemini_client, progress)

    # 3. Analyse -----------------------------------------------------------
    progress("Understanding the notice with AI", 0.4)
    ai_result, model_used = analyse_with_gemini_meta(
        pages=extracted.pages, student_profile=normalized_profile, client=gemini_client
    )

    # 4. Validate ----------------------------------------------------------
    progress("Checking every fact against the PDF", 0.72)
    vkw = dict(
        page_methods=extracted.page_methods,
        page_confidences=extracted.page_confidences,
        word_confidence_records=extracted.word_confidence_records,
        alt_pages=extracted.alt_pages,
    )
    pages_by_num = extracted.pages

    raw_sections: dict[str, list[dict[str, Any]]] = {
        "deadlines": [d.model_dump() for d in ai_result.deadlines],
        "eligibility": [e.model_dump() for e in ai_result.eligibility if (e.text or "").strip()],
        "required_documents": [d.model_dump() for d in ai_result.required_documents if (d.text or "").strip()],
        "instructions": [i.model_dump() for i in ai_result.instructions if (i.text or "").strip()],
        "tasks": [t.model_dump() for t in ai_result.tasks if (t.text or "").strip()],
    }

    def _validate(section: str, raw: dict[str, Any]) -> dict[str, Any]:
        if section == "deadlines":
            return validate_deadline_item(raw, pages_by_num, **vkw)
        return validate_extracted_item(raw, pages_by_num, **vkw)

    validated: dict[str, list[dict[str, Any]]] = {
        sec: [_validate(sec, raw) for raw in items] for sec, items in raw_sections.items()
    }

    # 5. Repair pass -------------------------------------------------------
    repaired_count = 0
    if config.REPAIR_PASS_ENABLED:
        failed = [
            {"ref": f"{sec}:{i}", "text": raw_sections[sec][i].get("text", ""), "excerpt": v.get("excerpt", "")}
            for sec, items in validated.items()
            for i, v in enumerate(items)
            if v.get("match_type") not in _MATCHED and raw_sections[sec][i].get("status") != "needs_check"
        ][:25]
        if failed:
            progress("Double-checking unclear facts", 0.82)
            try:
                fixes = repair_citations(pages_by_num, failed, client=gemini_client)
            except AnalysisError as exc:  # repair is a bonus; never fail the analysis
                log.info("Repair pass skipped: %s", exc)
                fixes = {}
            for ref, fix in fixes.items():
                try:
                    sec, idx_s = ref.split(":")
                    idx = int(idx_s)
                    raw = dict(raw_sections[sec][idx])
                except (ValueError, KeyError, IndexError):
                    continue
                raw.update(source_page=fix.get("source_page"), excerpt=fix.get("excerpt", ""))
                if sec == "deadlines":
                    # Keep the AI's date; it must still appear in the new excerpt to verify.
                    pass
                revalidated = _validate(sec, raw)
                if revalidated.get("match_type") in _MATCHED:
                    revalidated["match_type"] = "repaired"
                    validated[sec][idx] = revalidated
                    raw_sections[sec][idx] = raw
                    repaired_count += 1

    # 6. Personalise -------------------------------------------------------
    progress("Personalising for your profile", 0.9)
    eligibility: list[dict[str, Any]] = []
    for raw, base in zip(raw_sections["eligibility"], validated["eligibility"]):
        applies, reason = evaluate_eligibility_with_reason(
            {**base, "applies_to_student": raw.get("applies_to_student", "unknown")}, normalized_profile
        )
        eligibility.append({**base, "applies_to_student": applies, "reason": reason})

    deadline_dates = {d["date"] for d in validated["deadlines"] if d.get("date")}
    tasks: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    seen_ids: set[str] = set()
    for raw, checked in zip(raw_sections["tasks"], validated["tasks"]):
        task_text = str(raw.get("text") or "").strip()
        norm = re.sub(r"\s+", " ", task_text.lower()).strip()
        if norm in seen_texts:
            continue
        seen_texts.add(norm)
        raw_deadline = raw.get("deadline")
        parsed = parse_explicit_date(raw_deadline) if raw_deadline else None
        if parsed and parsed in deadline_dates:
            final_deadline: str | None = parsed
        else:
            final_deadline = None
            if raw_deadline is not None:
                checked["status"] = "needs_check"
        tasks.append(
            {
                "id": _generate_task_id(norm, checked["source_page"], final_deadline, seen_ids),
                "text": task_text,
                "deadline": final_deadline,
                "source_page": checked["source_page"],
                "excerpt": checked["excerpt"],
                "status": checked["status"],
                "completed": False,
                "category": raw.get("category") or "other",
                "match_type": checked.get("match_type", ""),
            }
        )

    verdicts = [e["applies_to_student"] for e in eligibility]
    if "no" in verdicts:
        overall = "no"
    elif verdicts and all(v == "yes" for v in verdicts):
        overall = "yes"
    else:
        overall = "unknown"

    all_items = [*validated["deadlines"], *eligibility, *validated["required_documents"],
                 *validated["instructions"], *tasks]
    meta = {
        "model": model_used,
        "filename": filename,
        "analysed_at": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(time.monotonic() - started, 1),
        "total_pages": extracted.total_pages,
        "ocr_pages": [p for p, m in extracted.page_methods.items() if m == "tesseract"],
        "vision_pages": vision_pages,
        "items_total": len(all_items),
        "items_verified": sum(1 for i in all_items if i.get("status") == "verified"),
        "items_needs_check": sum(1 for i in all_items if i.get("status") == "needs_check"),
        "pages_relocated": sum(1 for i in all_items if i.get("match_type") == "relocated"),
        "citations_repaired": repaired_count,
        "from_cache": False,
    }

    notice_payload = NoticeOutput(
        id=notice_id,
        title=(ai_result.title or "").strip() or "Untitled Notice",
        notice_type=ai_result.notice_type or "general",
        issuing_authority=(ai_result.issuing_authority or "").strip(),
        summary=(ai_result.summary or "").strip(),
        key_points=[k.strip() for k in ai_result.key_points if k and k.strip()][:6],
        overall_applicability=overall,
        deadlines=validated["deadlines"],
        eligibility=eligibility,
        required_documents=validated["required_documents"],
        instructions=validated["instructions"],
        tasks=tasks,
        meta=meta,
    ).model_dump()

    # 7. Persist -----------------------------------------------------------
    progress("Saving", 0.97)
    try:
        saved = database.save_notice(notice_payload, db_path=db_path)
    except AnalysisError:
        raise
    except Exception as exc:
        raise AnalysisError("Failed to persist analysed notice.") from exc
    database.save_pdf(notice_id, bytes(pdf_bytes), filename, db_path=db_path)
    progress("Done", 1.0)
    return saved
