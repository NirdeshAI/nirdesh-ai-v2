"""Upload & analyse page."""

from __future__ import annotations

import streamlit as st

import backend_interface as api
from ui import team
from ui.components import esc, open_notice, relative
from ui.sample import sample_notice_pdf

st.markdown("# Read a notice")
st.markdown(
    "<p class='nd-summary nd-muted'>Upload a circular or notice PDF, even a phone scan. "
    "You'll get what it says, whether it applies to you, and a checklist with dates. "
    "Every fact is matched back to the PDF.</p>",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- your week
history = api.get_history()
if history:
    upcoming = api.get_upcoming_deadlines()
    week = [d for d in upcoming if d["days_left"] <= 7]
    open_tasks = sum(h["task_count"] - h.get("done_count", 0) for h in history)
    with st.container(border=True):
        st.markdown("### Your week")
        m1, m2, m3 = st.columns(3)
        m1.metric("Due in 7 days", len(week))
        m2.metric("Tasks left", open_tasks)
        m3.metric("Saved notices", len(history))
        for i, d in enumerate(week[:3]):
            c1, c2 = st.columns([0.8, 0.2], vertical_alignment="center")
            colour = "#C2362F" if d["days_left"] <= 3 else "#2B4BCE"
            c1.markdown(f"<b style='color:{colour}'>{relative(d['date']).capitalize()}</b>: "
                        f"{esc(d['text'])} <span class='nd-muted'>({esc(d['notice_title'][:40])})</span>",
                        unsafe_allow_html=True)
            if c2.button("Open", key=f"wk_{i}", use_container_width=True):
                open_notice(d["notice_id"])
        if not week:
            st.caption("Nothing due this week.")

status = api.get_system_status()
if not status["ai_configured"]:
    st.error("The AI key isn't set up yet, so notices can't be read. Open **Setup & status** to add it.")
    if st.button("Open setup"):
        st.switch_page("ui/views/settings.py")
    st.stop()

profile = api.load_profile()
filled = sum(1 for v in profile.values() if v)
if filled < 4:
    c1, c2 = st.columns([0.75, 0.25], vertical_alignment="center")
    c1.info(f"Your profile is {filled}/4 complete. Without it, eligibility shows as \"can't tell\".")
    if c2.button("Complete profile", use_container_width=True):
        st.switch_page("ui/views/profile.py")

files = st.file_uploader(
    "Notice PDFs", type=["pdf"], accept_multiple_files=True,
    help="Up to 25 pages each. Scanned or photographed notices work too.",
)
if not files:
    c1, c2 = st.columns([0.68, 0.32], vertical_alignment="center")
    c1.markdown("<span class='nd-muted'>No notice handy? Try a sample scholarship circular to see how it works.</span>",
                unsafe_allow_html=True)
    if c2.button("Try a sample notice", use_container_width=True):
        st.session_state["run_sample"] = True

again = st.toggle("Analyse again even if I've uploaded this before", value=False,
                  help="Normally a notice you've already analysed opens instantly from your saved notices.")

class _Sample:
    name = "sample-scholarship-notice.pdf"

    def getvalue(self) -> bytes:
        return sample_notice_pdf()


run_sample = st.session_state.pop("run_sample", False)
clicked = bool(files) and st.button(f"Analyse {len(files)} notice{'s' if len(files) > 1 else ''}", type="primary")
if clicked or run_sample:
    done: list[dict] = []
    for f in (files if clicked else [_Sample()]):
        with st.status(f"Reading {f.name}", expanded=True) as box:
            bar = st.progress(0.0)
            step = st.empty()

            def progress(label: str, frac: float) -> None:
                bar.progress(min(max(frac, 0.0), 1.0))
                step.markdown(f"<span class='nd-muted'>{label}…</span>", unsafe_allow_html=True)

            try:
                result = api.analyse_notice(f.getvalue(), profile, filename=f.name,
                                            force_refresh=again, progress=progress)
            except api.AnalysisError as exc:
                box.update(label=f"{f.name}: couldn't read it", state="error", expanded=True)
                st.error(str(exc))
                continue
            meta = result.get("meta", {})
            note = "opened from saved notices" if meta.get("from_cache") else (
                f"{meta.get('items_verified', 0)} of {meta.get('items_total', 0)} facts found in the PDF")
            box.update(label=f"{result['title']}: {note}", state="complete", expanded=False)
            done.append(result)

    if len(done) == 1:
        open_notice(done[0]["id"])
    elif done:
        st.success(f"Read {len(done)} notices. Open one below or see them all in **My deadlines**.")
        for r in done:
            if st.button(f"Open: {r['title']}", key=f"open_{r['id']}"):
                open_notice(r["id"])

with st.expander("What happens to my file?"):
    st.markdown(
        "- The text is read on this computer. Scanned pages use OCR; very blurry pages are read by Gemini Vision.\n"
        "- The text (not your file name) is sent to Google Gemini to understand it.\n"
        "- Results and the PDF are saved only in the local `data/` folder so you can reopen them."
    )

st.write("")
st.divider()
team.render()
