"""The 4-field student profile."""

from __future__ import annotations

import streamlit as st

import backend_interface as api

st.markdown("# My profile")
st.markdown("<p class='nd-muted nd-summary'>NIRDESH uses these four details to tell you whether a notice "
            "applies to you. Nothing else about you is assumed: marks, category and income are never guessed.</p>",
            unsafe_allow_html=True)

COURSES = ["B.Tech", "B.E.", "M.Tech", "BCA", "MCA", "BBA", "MBA", "B.Sc", "M.Sc", "B.Com", "M.Com",
           "B.A.", "M.A.", "B.Pharm", "MBBS", "LLB", "B.Arch", "Diploma", "Ph.D"]
BRANCHES = ["CSE", "IT", "ECE", "EEE", "EE", "ME", "CE", "Chemical Engineering", "AI & DS", "AI & ML",
            "Data Science", "Biotechnology", "Not applicable"]
YEARS = ["1st year", "2nd year", "3rd year", "4th year", "5th year"]
OTHER = "Other (type it)"


def pick(label: str, options: list[str], current: str, key: str, help_text: str) -> str:
    opts = ["", *options, OTHER]
    idx = opts.index(current) if current in opts else (len(opts) - 1 if current else 0)
    choice = st.selectbox(label, opts, index=idx, key=key, help=help_text,
                          format_func=lambda o: o or "Choose…")
    if choice == OTHER:
        return st.text_input(f"Your {label.lower()}", value=current if current not in opts else "", key=f"{key}_t")
    return choice


p = api.load_profile() or {"college": "", "course": "", "branch": "", "academic_year": ""}
with st.form("profile"):
    college = st.text_input("College", value=p.get("college", ""), placeholder="e.g. IET Lucknow")
    c1, c2, c3 = st.columns(3)
    with c1:
        course = pick("Course", COURSES, p.get("course", ""), "course", "Your degree programme")
    with c2:
        branch = pick("Branch", BRANCHES, p.get("branch", ""), "branch", "Your department or specialisation")
    with c3:
        year = pick("Year", YEARS, p.get("academic_year", ""), "year", "Your current year of study")
    saved = st.form_submit_button("Save profile", type="primary")

if saved:
    new = {"college": college, "course": course,
           "branch": "" if branch == "Not applicable" else branch, "academic_year": year}
    if api.save_profile(new):
        st.success("Profile saved. New notices will be checked against it.")
        if api.get_history():
            st.caption("Notices you analysed before keep their old result. Open one and choose "
                       "**Analyse again** under **File & details** to re-check it.")
    else:
        st.error("The profile couldn't be saved. Check that the data folder is writable.")
