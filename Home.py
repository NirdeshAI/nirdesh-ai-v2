"""NIRDESH AI: run with  `streamlit run Home.py`."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

ICON = Path(__file__).parent / "assets" / "favicon.png"
st.set_page_config(page_title="NIRDESH AI", page_icon=str(ICON) if ICON.exists() else "📌", layout="wide", initial_sidebar_state="auto")

import backend_interface as api  # noqa: E402
from ui import theme  # noqa: E402

theme.apply()

pages = [
    st.Page("ui/views/analyse.py", title="Read a notice", icon="📄", default=True),
    st.Page("ui/views/notice.py", title="Current notice", icon="📌"),
    st.Page("ui/views/deadlines.py", title="My deadlines", icon="⏰"),
    st.Page("ui/views/history.py", title="Saved notices", icon="🗂️"),
    st.Page("ui/views/profile.py", title="My profile", icon="🎓"),
    st.Page("ui/views/settings.py", title="Setup & status", icon="⚙️"),
    st.Page("ui/views/about.py", title="About & team", icon="👥"),
]
nav = st.navigation(pages)

with st.sidebar:
    st.markdown(
        "<div class='nd-display' style='font-size:1.55rem;font-weight:800;line-height:1'>NIRDESH</div>"
        "<div class='nd-muted' style='margin:4px 0 14px'>College notices, turned into a to-do list.</div>",
        unsafe_allow_html=True,
    )
    upcoming = api.get_upcoming_deadlines()
    soon = [d for d in upcoming if d["days_left"] <= 7]
    if soon:
        first = soon[0]
        when = "today" if first["days_left"] == 0 else (
            "tomorrow" if first["days_left"] == 1 else f"in {first['days_left']} days")
        st.markdown(
            f"<div style='background:#FBE7E5;color:#C2362F;padding:10px 12px;border-radius:8px;"
            f"font-weight:700;margin-bottom:8px'>{len(soon)} deadline{'s' if len(soon) > 1 else ''} this week"
            f"<div style='font-weight:400;color:#14213D;margin-top:2px'>Next: {first['text'][:60]} ({when})</div></div>",
            unsafe_allow_html=True,
        )
    profile = api.load_profile()
    if not any(profile.values()):
        st.caption("Tip: fill in **My profile** so NIRDESH can tell which notices apply to you.")

nav.run()
