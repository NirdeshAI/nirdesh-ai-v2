"""About NIRDESH AI and the team."""

from __future__ import annotations

import streamlit as st

from ui import team

st.markdown("# About NIRDESH")
st.markdown(
    "<p class='nd-summary'>College notices are long, scanned and easy to miss. NIRDESH reads them for you, "
    "tells you whether they apply to you, and turns them into a checklist with dates. "
    "Every fact links back to the line in the PDF, so you never have to take the AI's word for it.</p>",
    unsafe_allow_html=True,
)

steps = [
    ("Upload", "Drop in a notice PDF, typed or a phone scan."),
    ("Read", "Text is extracted; blurry scans are cleaned up or read by Gemini Vision."),
    ("Understand", "Gemini pulls out dates, eligibility, documents, rules and tasks."),
    ("Check", "Every quote is matched against the PDF. Anything unclear is marked Check this."),
    ("Act", "Tick off tasks, add dates to your calendar, share with friends."),
]
cols = st.columns(len(steps))
for i, (col, (title, body)) in enumerate(zip(cols, steps), start=1):
    col.markdown(f"**{i}. {title}**  \n<span class='nd-muted'>{body}</span>", unsafe_allow_html=True)

st.write("")
st.divider()
team.render()
