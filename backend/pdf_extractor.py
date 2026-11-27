"""Hybrid PDF text extraction: native text first, then improved Tesseract OCR.

Improvements over the first version
-----------------------------------
* Image clean-up before OCR (greyscale, auto-contrast, gentle sharpening) and
  automatic rotation correction for sideways / upside-down scans.
* A second Tesseract layout mode (``--psm 6``) is tried on low-confidence pages;
  the result with the higher mean confidence wins.
* Pages are OCR'd in parallel (Tesseract runs as a subprocess, so threads scale).
* Pages whose OCR is still weak, or every scanned page when Tesseract is not
  installed, are flagged as *vision candidates*. The processor can then ask
  Gemini Vision to transcribe them, keeping Tesseract's text as an independent
  cross-check (see ``ExtractedPDF.alt_pages``).
"""

from __future__ import annotations

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from backend import config
from backend.schemas import AnalysisError


@dataclass
class ExtractedPDF:
    """Page-wise text and extraction confidence metadata."""

    pages: dict[int, str]
    total_pages: int
    empty_pages: list[int]
    total_chars: int
    page_methods: dict[int, str]
    ocr_required_pages: list[int]
    page_confidences: dict[int, float | None] = field(default_factory=dict)
    word_confidences: dict[int, list[float]] = field(default_factory=dict)
    word_confidence_records: dict[int, list[tuple[str, float]]] = field(default_factory=dict)
    # New: pages that would benefit from Gemini Vision, with PNG renders.
    vision_candidates: list[int] = field(default_factory=list)
    page_images: dict[int, bytes] = field(default_factory=dict)
    # New: secondary text per page (Tesseract text when Vision became primary).
    alt_pages: dict[int, str] = field(default_factory=dict)
    ocr_available: bool = True


class WordConfidenceScores(list[float]):
    """List-compatible confidence scores with their corresponding OCR words."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[tuple[str, float]] = []


# ---------------------------------------------------------------------------
# Page analysis helpers
# ---------------------------------------------------------------------------
def _image_coverage(page: pymupdf.Page) -> float:
    """Estimate image coverage of a PDF page."""
    page_area = page.rect.width * page.rect.height
    if page_area <= 0:
        return 0.0
    image_area = 0.0
    try:
        for image in page.get_image_info():
            bbox = image.get("bbox")
            if bbox:
                rect = pymupdf.Rect(bbox) & page.rect
                image_area += max(0.0, rect.width * rect.height)
    except Exception:
        return 0.0
    return min(image_area / page_area, 1.0)


def _has_corrupted_text(text: str) -> bool:
    """Detect obvious corruption in an existing text layer."""
    if not text:
        return False
    replacement_count = text.count("�")
    unusual_count = sum(1 for char in text if ord(char) < 32 and char not in "\n\r\t")
    # Text layers made by broken fonts often have almost no vowels / spaces.
    letters = [c for c in text.lower() if c.isalpha()]
    if len(letters) > 200:
        vowel_ratio = sum(c in "aeiou" for c in letters) / len(letters)
        if vowel_ratio < 0.12 and all(ord(c) < 128 for c in letters[:200]):
            return True
    return (replacement_count + unusual_count) / max(len(text), 1) > 0.02


def _page_needs_ocr(text: str, image_coverage: float) -> bool:
    """Decide whether a page should be processed with OCR."""
    usable_chars = len(re.sub(r"\s+", "", text))
    if usable_chars < 50:
        return True
    if image_coverage >= 0.35 and usable_chars < 150:
        return True
    return _has_corrupted_text(text)


def _get_page_text(page: pymupdf.Page) -> str:
    """Native text in natural reading order (handles multi-column layouts)."""
    try:
        return page.get_text("text", sort=True) or ""
    except TypeError:  # very old PyMuPDF
        return page.get_text("text") or ""


# ---------------------------------------------------------------------------
# Tesseract
# ---------------------------------------------------------------------------
def _get_tesseract():
    """Load and configure Tesseract only when OCR is required."""
    try:
        import pytesseract
    except ImportError as exc:
        raise AnalysisError(
            "OCR dependencies are missing. Install the backend requirements "
            "using: pip install -r requirements-backend.txt"
        ) from exc

    executable = Path(config.TESSERACT_CMD)
    if not executable.is_file():
        import shutil

        resolved = shutil.which(config.TESSERACT_CMD)
        if not resolved:
            raise AnalysisError(
                "Tesseract OCR was not found. Install Tesseract or configure "
                "TESSERACT_CMD in your environment."
            )
        executable = Path(resolved)

    pytesseract.pytesseract.tesseract_cmd = str(executable)
    if config.TESSDATA_PREFIX:
        os.environ["TESSDATA_PREFIX"] = config.TESSDATA_PREFIX

    try:
        pytesseract.get_tesseract_version()
        installed_languages = pytesseract.get_languages(config="")
    except Exception as exc:
        raise AnalysisError(
            "Tesseract could not be started. Check its installation and TESSERACT_CMD configuration."
        ) from exc

    requested = [lang.strip() for lang in config.OCR_LANGUAGES.split("+") if lang.strip()]
    missing = [lang for lang in requested if lang not in installed_languages]
    if not requested or missing:
        raise AnalysisError(
            f"Required Tesseract language data is unavailable: {', '.join(missing) or 'no valid language'}. "
            "Install the language data or update OCR_LANGUAGES."
        )
    return pytesseract


def _preprocess(image):
    """Greyscale only. Benchmarks showed sharpening/auto-contrast *hurt* noisy scans."""
    from PIL import ImageOps

    return ImageOps.grayscale(image)


def _denoise(image):
    """Median filter: removes speckle/salt noise from photocopies and phone photos."""
    from PIL import ImageFilter

    return image.filter(ImageFilter.MedianFilter(3))


def _auto_rotate(image, pytesseract: Any):
    """Rotate the page upright using Tesseract's orientation detection (if available)."""
    try:
        osd = pytesseract.image_to_osd(image, config="--psm 0", timeout=5)
        match = re.search(r"Rotate:\s+(\d+)", osd)
        angle = int(match.group(1)) if match else 0
        if angle in (90, 180, 270):
            return image.rotate(-angle, expand=True)
    except Exception:
        pass  # osd.traineddata missing or too little text: keep as is
    return image


def _ocr_image(image, pytesseract: Any, psm: int, timeout: float, page_num: int):
    """Run Tesseract once and return (text, mean_conf, WordConfidenceScores)."""
    data = pytesseract.image_to_data(
        image,
        lang=config.OCR_LANGUAGES,
        config=f"--psm {psm} --oem 1 -c preserve_interword_spaces=1",
        output_type=pytesseract.Output.DICT,
        timeout=timeout,
    )
    line_parts: dict[tuple[int, int, int], list[str]] = {}
    word_scores = WordConfidenceScores()
    words = data.get("text", [])
    confidences = data.get("conf", [])

    for index, raw_word in enumerate(words):
        word = str(raw_word).strip()
        if not word:
            continue
        try:
            confidence = float(confidences[index])
        except (ValueError, TypeError, IndexError):
            confidence = -1.0
        if confidence >= 0:
            word_scores.append(confidence)
            word_scores.records.append((word, confidence))
        try:
            key = (int(data["block_num"][index]), int(data["par_num"][index]), int(data["line_num"][index]))
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            raise AnalysisError(f"OCR returned invalid word-position data on page {page_num}.") from exc
        line_parts.setdefault(key, []).append(word)

    text = "\n".join(" ".join(ws) for ws in line_parts.values() if ws)
    mean = sum(word_scores) / len(word_scores) if word_scores else 0.0
    return text, mean, word_scores


def _render_page(page: pymupdf.Page, page_num: int, dpi: int):
    """Render a page to a PIL image within the configured pixel budget."""
    from PIL import Image

    scale = dpi / 72.0
    pixels = page.rect.width * scale * page.rect.height * scale
    budget = min(config.OCR_MAX_PIXELS, getattr(config, "OCR_TARGET_PIXELS", config.OCR_MAX_PIXELS))
    if pixels > budget:
        # Scale down instead of failing: big scans are common from phones.
        scale *= (budget / pixels) ** 0.5
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    if pixmap.width * pixmap.height > config.OCR_MAX_PIXELS * 1.01:
        raise AnalysisError(f"Page {page_num} exceeds the configured OCR pixel limit.")
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def _png_bytes(page: pymupdf.Page, dpi: int = 170) -> bytes:
    return page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False).tobytes("png")


def _ocr_rendered(image, page_num: int, pytesseract: Any, deadline: float):
    """OCR one rendered page with pre-processing, rotation fix and a second layout pass."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AnalysisError("The PDF exceeded the total OCR processing time limit.")
    timeout = min(config.OCR_PAGE_TIMEOUT_SECONDS, remaining)
    try:
        prepared = _auto_rotate(_preprocess(image), pytesseract)
        best = _ocr_image(prepared, pytesseract, 3, timeout, page_num)
        # Second chances only for weak pages: denoise, then a uniform-block layout.
        attempts = ((lambda: _denoise(prepared), 3), (None, 6))
        best_image = prepared
        for make_variant, psm in attempts:
            if best[1] >= config.OCR_MIN_PAGE_CONFIDENCE:
                break
            left = deadline - time.monotonic()
            if left < 2:
                break
            variant = make_variant() if make_variant else best_image
            try:
                candidate = _ocr_image(variant, pytesseract, psm, min(timeout, left), page_num)
            except Exception:
                continue  # a failed second chance never loses the first result
            if candidate[1] > best[1] and candidate[0].strip():
                best, best_image = candidate, variant
        return best
    except AnalysisError:
        raise
    except Exception as exc:
        message = str(exc).lower()
        if "timeout" in message or "timed out" in message:
            raise AnalysisError(
                f"OCR timed out while processing page {page_num}. Please try a smaller or clearer PDF."
            ) from exc
        raise AnalysisError(
            f"OCR failed while processing page {page_num}. Please verify the PDF and Tesseract installation."
        ) from exc
    finally:
        image.close()


def _run_page_ocr(page: pymupdf.Page, page_num: int, pytesseract: Any, started_at: float):
    """Backward-compatible single-page OCR entry point."""
    image = _render_page(page, page_num, config.OCR_DPI)
    return _ocr_rendered(image, page_num, pytesseract, started_at + config.OCR_TOTAL_TIMEOUT_SECONDS)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def extract_pdf_pages(pdf_bytes: bytes, *, allow_vision_fallback: bool = False) -> ExtractedPDF:
    """Extract native text first and OCR only pages that need it.

    With ``allow_vision_fallback`` the function does not fail when Tesseract is
    missing or a page is unreadable; instead it returns those pages in
    ``vision_candidates`` (with PNG renders) for Gemini Vision.
    """
    if not isinstance(pdf_bytes, (bytes, bytearray, memoryview)):
        raise AnalysisError("Invalid PDF input: expected PDF file bytes.")
    raw_bytes = bytes(pdf_bytes)
    if not raw_bytes:
        raise AnalysisError("The uploaded PDF file is empty.")

    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception as exc:
        raise AnalysisError(
            "Unable to read the uploaded file as a valid PDF. Please verify the file is not corrupted."
        ) from exc

    try:
        if doc.is_encrypted and doc.needs_pass:
            raise AnalysisError("This PDF is password-protected or encrypted. Please upload an unlocked PDF.")
        total_pages = len(doc)
        if total_pages == 0:
            raise AnalysisError("The uploaded PDF contains no pages.")
        if total_pages > config.MAX_PDF_PAGES:
            raise AnalysisError(
                f"This notice has {total_pages} pages, which exceeds the "
                f"current MVP limit of {config.MAX_PDF_PAGES} pages."
            )

        pages: dict[int, str] = {}
        page_methods: dict[int, str] = {}
        page_confidences: dict[int, float | None] = {}
        word_confidences: dict[int, list[float]] = {}
        word_confidence_records: dict[int, list[tuple[str, float]]] = {}
        ocr_required_pages: list[int] = []
        vision_candidates: list[int] = []
        page_images: dict[int, bytes] = {}
        ocr_available = True

        for idx in range(total_pages):
            page_num = idx + 1
            try:
                page = doc.load_page(idx)
                text = _get_page_text(page)
                coverage = _image_coverage(page)
            except Exception as exc:
                raise AnalysisError(f"Failed to extract text from page {page_num} of the PDF.") from exc
            pages[page_num] = text
            page_methods[page_num] = "pymupdf"
            page_confidences[page_num] = None
            word_confidences[page_num] = []
            word_confidence_records[page_num] = []
            if _page_needs_ocr(text, coverage):
                ocr_required_pages.append(page_num)

        if len(ocr_required_pages) > config.OCR_MAX_PAGES:
            raise AnalysisError(
                f"This PDF requires OCR on {len(ocr_required_pages)} pages, which exceeds the "
                f"configured limit of {config.OCR_MAX_PAGES} pages."
            )

        if ocr_required_pages:
            try:
                pytesseract = _get_tesseract()
            except AnalysisError:
                if not allow_vision_fallback:
                    raise
                pytesseract = None
                ocr_available = False

            if pytesseract is not None:
                started = time.monotonic()
                deadline = started + config.OCR_TOTAL_TIMEOUT_SECONDS
                # Render sequentially (PyMuPDF is not thread-safe), OCR in parallel.
                rendered = [(n, _render_page(doc.load_page(n - 1), n, config.OCR_DPI)) for n in ocr_required_pages]
                workers = max(1, min(config.OCR_WORKERS, len(rendered)))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {n: pool.submit(_ocr_rendered, img, n, pytesseract, deadline) for n, img in rendered}
                    results = {}
                    for n, fut in futures.items():
                        try:
                            results[n] = fut.result()
                        except AnalysisError:
                            if not allow_vision_fallback:
                                raise
                            results[n] = ("", 0.0, WordConfidenceScores())

                for page_num in ocr_required_pages:
                    ocr_text, mean_confidence, word_scores = results[page_num]
                    if ocr_text.strip():
                        pages[page_num] = ocr_text
                        page_methods[page_num] = "tesseract"
                        page_confidences[page_num] = mean_confidence
                        word_confidences[page_num] = list(word_scores)
                        word_confidence_records[page_num] = list(getattr(word_scores, "records", []))
                    if allow_vision_fallback and (
                        not ocr_text.strip() or mean_confidence < config.OCR_MIN_PAGE_CONFIDENCE
                    ):
                        vision_candidates.append(page_num)
            elif allow_vision_fallback:
                vision_candidates = list(ocr_required_pages)

            for page_num in vision_candidates:
                page_images[page_num] = _png_bytes(doc.load_page(page_num - 1))

        total_chars = sum(len(t) for t in pages.values())
        if total_chars > config.MAX_EXTRACTED_CHARS:
            raise AnalysisError(
                f"This notice's extracted text ({total_chars:,} characters) exceeds the "
                f"current MVP processing limit of {config.MAX_EXTRACTED_CHARS:,} characters."
            )

        empty_pages = [n for n, t in pages.items() if not re.sub(r"\s+", "", t)]
        non_ws = sum(len(re.sub(r"\s+", "", t)) for t in pages.values())
        if non_ws < 5 and not vision_candidates:
            raise AnalysisError(
                "No usable text could be extracted from this PDF, even after OCR. "
                "Please upload a clearer or text-based PDF."
            )

        return ExtractedPDF(
            pages=pages,
            total_pages=total_pages,
            empty_pages=empty_pages,
            total_chars=total_chars,
            page_methods=page_methods,
            ocr_required_pages=ocr_required_pages,
            page_confidences=page_confidences,
            word_confidences=word_confidences,
            word_confidence_records=word_confidence_records,
            vision_candidates=vision_candidates,
            page_images=page_images,
            ocr_available=ocr_available,
        )
    finally:
        doc.close()


def format_pages_for_prompt(pages: dict[int, str]) -> str:
    """Format 1-indexed pages clearly for Gemini prompt input."""
    sections: list[str] = []
    for page_num in sorted(pages.keys()):
        page_text = pages[page_num].strip() or "[NO EXTRACTABLE TEXT ON THIS PAGE]"
        sections.append(f"--- PAGE {page_num} ---\n{page_text}")
    return "\n\n".join(sections)


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def render_page_with_highlight(
    pdf_bytes: bytes,
    page_num: int,
    excerpt: str = "",
    dpi: int = 110,
) -> bytes | None:
    """Return a PNG of one page with the excerpt highlighted (best effort)."""
    try:
        doc = pymupdf.open(stream=bytes(pdf_bytes), filetype="pdf")
    except Exception:
        return None
    try:
        if not (1 <= page_num <= len(doc)):
            return None
        page = doc.load_page(page_num - 1)
        if excerpt:
            quads = page.search_for(excerpt.strip(), quads=True)
            if not quads:
                # Long excerpts often wrap; highlight its sentence-sized chunks instead.
                words = excerpt.split()
                for i in range(0, len(words), 6):
                    chunk = " ".join(words[i:i + 6])
                    if len(chunk) >= 8:
                        quads.extend(page.search_for(chunk, quads=True))
            if quads:
                annot = page.add_highlight_annot(quads)
                annot.set_colors(stroke=(1.0, 0.85, 0.1))
                annot.update()
        return page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False).tobytes("png")
    finally:
        doc.close()


def page_count(pdf_bytes: bytes) -> int:
    try:
        with pymupdf.open(stream=bytes(pdf_bytes), filetype="pdf") as doc:
            return len(doc)
    except Exception:
        return 0
