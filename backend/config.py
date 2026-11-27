
"""Configuration and environment loading for NIRDESH AI backend."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from backend.schemas import AnalysisError

BACKEND_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = BACKEND_DIR.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
DB_PATH: Path = DATA_DIR / "nirdesh_ai.db"
ENV_PATH: Path = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH, override=False)


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
        return value if value > 0 else default
    except ValueError:
        return default


def _get_float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
        return value if value > 0 else default
    except ValueError:
        return default


MAX_PDF_PAGES: int = _get_int_env("NIRDESH_MAX_PDF_PAGES", 25)
MAX_EXTRACTED_CHARS: int = _get_int_env("NIRDESH_MAX_EXTRACTED_CHARS", 120_000)
MAX_GEMINI_INPUT_CHARS: int = _get_int_env("NIRDESH_MAX_GEMINI_INPUT_CHARS", 100_000)
GEMINI_TIMEOUT_SECONDS: float = _get_float_env("NIRDESH_GEMINI_TIMEOUT", 60.0)
GEMINI_TEMPERATURE: float = 0.1
EVIDENCE_SIMILARITY_THRESHOLD: float = 0.92

# OCR configuration
def _get_bool_env(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


# Model fallback chain: the first available model is used. GEMINI_MODEL may hold a
# single model or a comma-separated list, which then replaces this default chain.
DEFAULT_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
)
# Cheaper/faster model for follow-up Q&A and repair passes (falls back to main chain).
GEMINI_FAST_MODEL: str = (os.getenv("GEMINI_FAST_MODEL") or "gemini-3.5-flash-lite").strip()

# Accuracy features
REPAIR_PASS_ENABLED: bool = _get_bool_env("NIRDESH_REPAIR_PASS", True)
VISION_FALLBACK_ENABLED: bool = _get_bool_env("NIRDESH_VISION_FALLBACK", True)
RESULT_CACHE_ENABLED: bool = _get_bool_env("NIRDESH_CACHE", True)
OCR_WORKERS: int = _get_int_env("NIRDESH_OCR_WORKERS", min(4, os.cpu_count() or 2))


def _default_tesseract() -> str:
    import shutil

    found = shutil.which("tesseract")
    if found:
        return found
    if os.name == "nt":
        return r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    for candidate in ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/usr/bin/tesseract"):
        if Path(candidate).is_file():
            return candidate
    return "tesseract"


TESSERACT_CMD: str = os.getenv("TESSERACT_CMD", "").strip() or _default_tesseract()
TESSDATA_PREFIX: str = os.getenv("TESSDATA_PREFIX", "").strip()
OCR_LANGUAGES: str = os.getenv("OCR_LANGUAGES", "eng").strip() or "eng"
OCR_DPI: int = _get_int_env("NIRDESH_OCR_DPI", 300)
OCR_MAX_PAGES: int = _get_int_env("NIRDESH_OCR_MAX_PAGES", 10)
OCR_PAGE_TIMEOUT_SECONDS: float = _get_float_env("NIRDESH_OCR_PAGE_TIMEOUT", 15.0)
OCR_TOTAL_TIMEOUT_SECONDS: float = _get_float_env("NIRDESH_OCR_TOTAL_TIMEOUT", 90.0)
OCR_MAX_PIXELS: int = _get_int_env("NIRDESH_OCR_MAX_PIXELS", 40_000_000)
# Pages are rendered at OCR_DPI but scaled down to about this many pixels: an A4
# page at 300 DPI is ~8.7 MP; larger renders slow Tesseract without helping accuracy.
OCR_TARGET_PIXELS: int = _get_int_env("NIRDESH_OCR_TARGET_PIXELS", 9_000_000)
OCR_MIN_WORD_CONFIDENCE: float = _get_float_env("NIRDESH_OCR_MIN_WORD_CONFIDENCE", 70.0)
OCR_MIN_PAGE_CONFIDENCE = _get_float_env(
    "NIRDESH_OCR_MIN_PAGE_CONFIDENCE", 80.0
)

OCR_MIN_DATE_TOKEN_CONFIDENCE = _get_float_env(
    "NIRDESH_OCR_MIN_DATE_TOKEN_CONFIDENCE", 90.0
)


def get_gemini_models() -> list[str]:
    """Return the ordered model chain to try."""
    load_dotenv(dotenv_path=ENV_PATH, override=False)
    raw = (os.getenv("GEMINI_MODEL") or "").strip()
    if raw and raw != "your_available_gemini_model":
        models = [m.strip() for m in raw.split(",") if m.strip()]
        # Always keep the defaults behind the user's choice as a safety net.
        return list(dict.fromkeys(models + list(DEFAULT_GEMINI_MODELS)))
    return list(DEFAULT_GEMINI_MODELS)


def get_gemini_config() -> tuple[str, str]:
    """Return (api_key, primary_model). GEMINI_MODEL is now optional."""
    load_dotenv(dotenv_path=ENV_PATH, override=False)

    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

    if not api_key or api_key == "your_api_key_here":
        raise AnalysisError(
            "Missing required AI configuration: GEMINI_API_KEY. "
            "Add it to your .env file (get a free key at https://aistudio.google.com/apikey)."
        )

    return api_key, get_gemini_models()[0]


def is_ai_configured() -> bool:
    try:
        get_gemini_config()
        return True
    except AnalysisError:
        return False
