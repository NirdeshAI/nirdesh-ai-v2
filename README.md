# NIRDESH AI

**Turn college notices into a clear, personal to-do list, with every fact traced back to the PDF.**

Upload a circular (typed or a phone scan). NIRDESH tells you what it says, whether it applies to
you, what to do and by when. Each fact links to the highlighted line in the original PDF.

## Quick start

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
# put your free key from https://aistudio.google.com/apikey into .env
streamlit run Home.py
```

Tesseract OCR is optional but recommended for scanned notices
(Windows installer: UB-Mannheim build; macOS: `brew install tesseract`; Linux: `apt install tesseract-ocr`).
Without it, scanned pages are read by Gemini Vision instead.

## What's in the app

| Page | What you can do |
|---|---|
| Read a notice | Upload one or many PDFs, watch live progress, re-analyse on demand |
| Current notice | Answer-first summary, days-left countdown, to-do checklist, dates, eligibility with reasons, documents checklist, rules, **Ask a question** chat, **Show in PDF** with highlighted source |
| My deadlines | Every date across all notices grouped by urgency; export to Google/Apple/Outlook calendar (.ics with a 1-day reminder) |
| Saved notices | Search and filter by type, see progress and next deadline |
| My profile | College, course, branch, year (dropdowns with "Other") |
| Setup & status | Checks your key and OCR, explains the ✓ / Check this marks |
| About & team | How it works, and the team |

**Also new:** "Your week" panel and a one-tap sample notice on the home page, a month calendar view of
deadlines, **Share on WhatsApp** / copy summary, and quick questions including **Explain in Hindi**.
Edit team names, roles and profile links in `ui/team.py`.

## What changed in version 2

### Accuracy
| Change | Why it matters |
|---|---|
| **Numbers must match exactly** in fuzzy evidence matching | v1 marked a misquoted date (10/12 vs 18/12 in the PDF) as *verified*. Now rejected. |
| **Word-boundary eligibility matcher** (`profile_matcher.py`) | v1 read "II year" as first year, "will **be** submitted" as B.E., "submit **it**," as IT branch. Benchmark: 6/12 → 12/12 correct. |
| **Wrong page numbers auto-corrected** | If the AI quotes correctly but cites the wrong page, the right page is found. |
| **Citation repair pass** | Items whose quote isn't found get one targeted re-check, then the same strict validation. |
| **Better OCR**: greyscale, auto-rotation, adaptive resolution, denoise + second layout pass on weak pages | Benchmark on noisy/rotated scans: 60% → 99% character accuracy; dates read 9/15 → 15/15. |
| **Gemini Vision for unreadable scans**, with Tesseract as an independent cross-check for numbers | Works even without Tesseract installed; dates/fees on vision pages are only marked ✓ if OCR agrees. |
| **Sharper prompt**: short verbatim quotes, notice type, key points, task order and categories | Short quotes verify more reliably. |
| Reading-order text extraction (`sort=True`) | Multi-column notices are read in the right order. |

### Models and efficiency
- Model fallback chain: `gemini-3.7-flash` → `3.6-flash` → `3.5-flash` → `2.5-flash`. Moves on automatically if a model is missing or out of quota; never hammers one model. `GEMINI_MODEL` is now optional.
- Re-uploading the same notice opens instantly from the cache (no AI call).
- Parallel OCR, rapidfuzz matching (much faster than difflib), SQLite WAL mode, cached client.

### New backend functions (original six unchanged)
`ask_notice`, `get_chat_history`, `clear_chat_history`, `delete_notice`, `get_notice_pdf`,
`get_page_preview`, `get_upcoming_deadlines`, `export_calendar_ics`, `get_system_status`.
`analyse_notice` accepts optional `filename=`, `force_refresh=`, `progress=`.

New output keys (additive): `notice_type`, `key_points`, `overall_applicability`, `meta`,
eligibility `reason`, task `category`, item `match_type`.

## Project structure

```text
Home.py                  Streamlit entry point
ui/                      theme, components, views/ (one file per page)
.streamlit/config.toml   colours and fonts
backend_interface.py     the only module the UI imports
backend/
  config.py              settings and model chain
  pdf_extractor.py       text + OCR + page highlighting
  gemini_service.py      analysis, repair, vision, Q&A
  evidence_validator.py  quote/date/confidence checks
  profile_matcher.py     course/year/branch matching
  notice_processor.py    the pipeline
  database.py            SQLite
tests/                   65 tests (pytest)
```

## Tests

```bash
python -m pytest -q
```

Tests use mocked Gemini responses. The OCR tests run real Tesseract when it is installed.

## Limits and honesty

- ✓ **Found in PDF** means the quote was found on the page (numbers exact) and passed OCR confidence checks. It does not prove every interpretation is right; that's why every item links to the source.
- Eligibility never assumes marks, category, income or attendance.
- Data (results and PDFs) stays in the local `data/` folder. Notice text is sent to Google Gemini.
- Do not commit `.env` or `data/`.
