"""Reusable UI pieces."""

from __future__ import annotations

import html
from datetime import date

import streamlit as st

import backend_interface as api

NOTICE_TYPES = {
    "scholarship": ("🎓", "Scholarship"), "examination": ("📝", "Exam"), "fee": ("💳", "Fees"),
    "admission": ("🏫", "Admission"), "placement": ("💼", "Placement"), "event": ("🎤", "Event"),
    "holiday": ("🌴", "Holiday"), "academic": ("📚", "Academic"), "hostel": ("🛏️", "Hostel"),
    "disciplinary": ("⚖️", "Rules"), "general": ("📌", "Notice"),
}
TASK_ICONS = {"apply": "✍️", "submit": "📤", "pay": "💳", "attend": "📍", "register": "🧾",
              "prepare": "🗂️", "contact": "☎️", "other": "•"}


def esc(text: object) -> str:
    return html.escape(str(text or ""))


def type_label(kind: str) -> str:
    icon, name = NOTICE_TYPES.get(kind or "general", NOTICE_TYPES["general"])
    return f"{icon} {name}"


def days_left(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        return (date.fromisoformat(iso) - date.today()).days
    except ValueError:
        return None


def fmt_date(iso: str | None) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso)
    return d.strftime("%a, %d %b %Y")


def relative(iso: str | None) -> str:
    n = days_left(iso)
    if n is None:
        return ""
    if n < 0:
        return f"{-n} day{'s' if n != -1 else ''} ago"
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    return f"in {n} days"


def date_chip(iso: str | None) -> str:
    if not iso:
        return '<span class="nd-date past" style="text-decoration:none">No fixed date</span>'
    n = days_left(iso)
    cls = "past" if n is not None and n < 0 else ("soon" if n is not None and n <= 3 else "")
    return f'<span class="nd-date {cls}">{fmt_date(iso)}, {relative(iso)}</span>'


def status_mark(status: str) -> str:
    if status == "verified":
        return '<span class="nd-mark ok" title="This was found word-for-word in your PDF">✓ Found in PDF</span>'
    if status == "needs_check":
        return '<span class="nd-mark chk" title="Could not be confirmed in the PDF. Read the original.">Check this</span>'
    return ""


def quote(excerpt: str, page: int | None) -> str:
    if not excerpt:
        return ""
    pg = f'<span class="pg">page {page}</span>' if page else ""
    return f'<div class="nd-quote"><mark>{esc(excerpt)}</mark>{pg}</div>'


@st.dialog("Where this comes from", width="large")
def source_dialog(notice_id: str, page: int | None, excerpt: str, status: str) -> None:
    st.markdown(quote(excerpt, page), unsafe_allow_html=True)
    if status == "needs_check":
        st.warning("NIRDESH could not confirm this exactly in the PDF. Read the highlighted page yourself.")
    if not page:
        st.info("No page was given for this item.")
        return
    png = api.get_page_preview(notice_id, page, excerpt)
    if png:
        st.image(png, caption=f"Page {page} — the matching text is highlighted", use_container_width=True)
    else:
        st.info("The original PDF isn't stored for this notice, so the page can't be shown.")


def item_row(notice_id: str, item: dict, key: str, *, title: str | None = None, extra: str = "") -> None:
    """One extracted fact with its evidence mark and a 'show source' button."""
    left, right = st.columns([0.82, 0.18], vertical_alignment="top")
    with left:
        st.markdown(
            f'<div class="nd-item"><div class="t">{esc(title or item.get("text"))} '
            f'{status_mark(item.get("status", ""))}</div>{extra}'
            f'{quote(item.get("excerpt", ""), item.get("source_page"))}</div>',
            unsafe_allow_html=True,
        )
    with right:
        if item.get("excerpt") or item.get("source_page"):
            if st.button("Show in PDF", key=f"src_{key}", use_container_width=True):
                source_dialog(notice_id, item.get("source_page"), item.get("excerpt", ""), item.get("status", ""))


def empty_state(title: str, body: str, button: str | None = None, page: str | None = None) -> None:
    st.markdown(f'<div class="nd-empty"><h3>{esc(title)}</h3><p class="nd-muted">{esc(body)}</p></div>',
                unsafe_allow_html=True)
    if button and page:
        st.write("")
        if st.button(button, type="primary"):
            st.switch_page(page)


def open_notice(notice_id: str) -> None:
    st.session_state["current_notice"] = notice_id
    st.switch_page("ui/views/notice.py")
