"""Setup help and system status."""

from __future__ import annotations

import streamlit as st

import backend_interface as api

st.markdown("# Setup & status")
s = api.get_system_status()


def row(ok: bool, good: str, bad: str, fix: str = "") -> None:
    if ok:
        st.markdown(f"✅ {good}")
    else:
        st.markdown(f"⚠️ **{bad}**" + (f"  \n<span class='nd-muted'>{fix}</span>" if fix else ""),
                    unsafe_allow_html=True)


row(s["ai_configured"], "Gemini key is set.", "Gemini key is missing.",
    "Create a free key at aistudio.google.com/apikey, then add GEMINI_API_KEY=... to the .env file "
    "in the project folder and restart the app.")
row(s["tesseract_available"], f"Tesseract OCR is installed (languages: {s['ocr_languages']}).",
    "Tesseract OCR isn't installed.",
    "Scanned notices will still work: they are read by Gemini Vision instead. Install Tesseract for "
    "faster, double-checked numbers.")
st.markdown(f"🤖 Models, tried in this order: {', '.join(s['models'])}")
st.markdown(f"🔁 Re-check unclear quotes: {'on' if s['repair_pass'] else 'off'}. "
            f"Reuse saved results: {'on' if s['cache'] else 'off'}. "
            f"Gemini Vision for blurry scans: {'on' if s['vision_fallback'] else 'off'}.")

with st.expander("How do the ✓ Found in PDF and Check this marks work?"):
    st.markdown(
        "Every date, rule and task comes with a quote from the PDF. NIRDESH searches the PDF for that quote.\n\n"
        "- **✓ Found in PDF**: the quote is on the page, and any numbers in it match exactly.\n"
        "- **Check this**: the quote couldn't be confirmed, the date is incomplete, or the scan was unclear. "
        "Tap **Show in PDF** and read the original.\n\n"
        "If the AI quotes the right text but names the wrong page, the page is fixed automatically."
    )
