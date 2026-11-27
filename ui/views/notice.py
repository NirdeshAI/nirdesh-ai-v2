"""One analysed notice: the answer first, then the plan, then the evidence."""

from __future__ import annotations

from urllib.parse import quote as urlquote

import streamlit as st

import backend_interface as api
from ui.components import (
    TASK_ICONS, date_chip, days_left, empty_state, esc, fmt_date, item_row, quote, status_mark, type_label,
)

history = api.get_history()
if not history:
    empty_state("No notice open", "Upload a notice PDF and it will appear here.", "Read a notice", "ui/views/analyse.py")
    st.stop()

ids = [h["id"] for h in history]
qid = st.query_params.get("id")
current = next((i for i in ids if qid and i.startswith(qid)), None) or st.session_state.get("current_notice")
if current not in ids:
    current = ids[0]
titles = {h["id"]: h["title"] for h in history}
if len(ids) > 1:
    current = st.selectbox("Notice", ids, index=ids.index(current), format_func=lambda i: titles[i],
                           label_visibility="collapsed")
st.session_state["current_notice"] = current
st.query_params["id"] = current[:12]  # bookmarkable link to this notice
n = api.get_notice(current)
if not n:
    st.error("This notice could not be loaded.")
    st.stop()

nid = n["id"]
tasks = n.get("tasks", [])
dated = sorted((d for d in n.get("deadlines", []) if d.get("date")), key=lambda d: d["date"])
upcoming = [d for d in dated if (days_left(d["date"]) or 0) >= 0]
nxt = upcoming[0] if upcoming else None

# ---------------------------------------------------------------- hero
verdict = n.get("overall_applicability", "unknown")
verdict_text = {
    "yes": "This applies to you",
    "no": "This probably isn't for you",
    "unknown": "Check the eligibility below" if n.get("eligibility") else "No eligibility rules stated",
}[verdict]
if nxt:
    left = days_left(nxt["date"])
    num = "Today" if left == 0 else str(left)
    lbl = "last day" if left == 0 else ("day left" if left == 1 else "days left")
    count = (f"<div class='nd-count'><div class='num {'urgent' if left <= 3 else ''}'>{num}</div>"
             f"<div class='lbl'>{lbl}<br>{esc(nxt['text'][:48])}</div></div>")
elif dated:
    count = "<div class='nd-count'><div class='lbl'>All dates in this notice have passed</div></div>"
else:
    count = "<div class='nd-count'><div class='lbl'>No dates in this notice</div></div>"

authority = n.get("issuing_authority")
st.markdown(
    f"<div class='nd-hero'><div>"
    f"<div class='kind'>{type_label(n.get('notice_type'))}</div>"
    f"<h1>{esc(n['title'])}</h1>"
    + (f"<div class='from'>From {esc(authority)}</div>" if authority else "")
    + f"<span class='nd-verdict {verdict}'>{verdict_text}</span>"
    f"</div>{count}</div>",
    unsafe_allow_html=True,
)

st.markdown(f"<p class='nd-summary'>{esc(n.get('summary'))}</p>", unsafe_allow_html=True)
if n.get("key_points"):
    st.markdown("<ul class='nd-points'>" + "".join(f"<li>{esc(k)}</li>" for k in n["key_points"]) + "</ul>",
                unsafe_allow_html=True)

# ---------------------------------------------------------------- share
def share_text(notice: dict) -> str:
    lines = [f"📌 {notice['title']}"]
    if notice.get("issuing_authority"):
        lines.append(f"From: {notice['issuing_authority']}")
    lines.append("")
    lines.append(notice.get("summary", ""))
    dates = sorted((d for d in notice.get("deadlines", []) if d.get("date")), key=lambda d: d["date"])
    if dates:
        lines += ["", "🗓️ Dates:"] + [f"• {fmt_date(d['date'])}: {d['text']}" for d in dates]
    docs = notice.get("required_documents", [])
    if docs:
        lines += ["", "📎 Documents:"] + [f"• {d['text']}" for d in docs]
    lines += ["", "Check the original notice before acting. Summarised with NIRDESH AI."]
    return "\n".join(lines)


text_to_share = share_text(n)
s1, s2, _ = st.columns([0.24, 0.24, 0.52])
s1.link_button("Share on WhatsApp", f"https://wa.me/?text={urlquote(text_to_share)}", use_container_width=True)
with s2.popover("Copy summary", use_container_width=True):
    st.caption("Use the copy icon at the top right of the box.")
    st.code(text_to_share, language=None, wrap_lines=True)

meta = n.get("meta", {})
if meta.get("items_needs_check"):
    st.caption(f"{meta['items_needs_check']} item(s) are marked **Check this**: they couldn't be matched "
               "exactly in the PDF. Tap **Show in PDF** to read the original.")

done = sum(1 for t in tasks if t.get("completed"))
tab_plan, tab_dates, tab_elig, tab_docs, tab_rules, tab_ask, tab_info = st.tabs([
    f"To-do ({done}/{len(tasks)})", f"Dates ({len(n.get('deadlines', []))})",
    "Who can apply", f"Documents ({len(n.get('required_documents', []))})",
    "Rules", "Ask a question", "File & details",
])

# ---------------------------------------------------------------- to-do
with tab_plan:
    if not tasks:
        st.info("This notice doesn't ask you to do anything specific.")
    else:
        st.progress(done / len(tasks), text=f"{done} of {len(tasks)} done")
        for t in tasks:
            c_body, c_src = st.columns([0.82, 0.18], vertical_alignment="top")
            with c_body:
                icon = TASK_ICONS.get(t.get("category", "other"), "•")
                checked = st.checkbox(f"{icon} **{t['text']}**", value=bool(t.get("completed")),
                                      key=f"task_{nid}_{t['id']}")
                if checked != bool(t.get("completed")):
                    api.save_task_status(nid, t["id"], checked)
                    if checked:
                        st.toast(f"Done: {t['text'][:50]}")
                    st.rerun()
                mark = "" if t.get("completed") else status_mark(t.get("status", ""))
                st.markdown(
                    f"<div style='margin:-8px 0 12px 28px'>{date_chip(t.get('deadline'))} {mark}</div>",
                    unsafe_allow_html=True,
                )
            with c_src:
                if t.get("excerpt") and st.button("Show in PDF", key=f"tsrc_{t['id']}", use_container_width=True):
                    from ui.components import source_dialog

                    source_dialog(nid, t.get("source_page"), t.get("excerpt", ""), t.get("status", ""))
        if done == len(tasks):
            st.success("Everything on this notice is done.")

# ---------------------------------------------------------------- dates
with tab_dates:
    deadlines = sorted(n.get("deadlines", []), key=lambda d: d.get("date") or "9999")
    if not deadlines:
        st.info("No dates found in this notice.")
    for i, d in enumerate(deadlines):
        item_row(nid, d, f"d{i}", extra=f"<div style='margin-top:4px'>{date_chip(d.get('date'))}</div>")
    if dated:
        st.download_button("Add these dates to my calendar (.ics)", api.export_calendar_ics(nid),
                           file_name="notice-dates.ics", mime="text/calendar")

# ---------------------------------------------------------------- eligibility
with tab_elig:
    elig = n.get("eligibility", [])
    if not elig:
        st.info("The notice doesn't list who can apply.")
    words = {"yes": ("✓ Matches you", "#1C7C54"), "no": ("✗ Not you", "#C2362F"),
             "unknown": ("? Can't tell", "#5B6478")}
    for i, e in enumerate(elig):
        label, colour = words[e.get("applies_to_student", "unknown")]
        extra = (f"<div class='why'><b style='color:{colour}'>{label}</b>"
                 + (f": {esc(e['reason'])}" if e.get("reason") else "") + "</div>")
        item_row(nid, e, f"e{i}", extra=extra)
    if elig and not any(api.load_profile().values()):
        if st.button("Fill my profile to check this"):
            st.switch_page("ui/views/profile.py")

# ---------------------------------------------------------------- documents
with tab_docs:
    docs = n.get("required_documents", [])
    if not docs:
        st.info("No documents are listed.")
    else:
        ready = 0
        for i, d in enumerate(docs):
            c1, c2 = st.columns([0.06, 0.94], vertical_alignment="top")
            got = c1.checkbox(" ", key=f"doc_{nid}_{i}", label_visibility="collapsed")
            ready += got
            with c2:
                item_row(nid, d, f"doc{i}")
        st.caption(f"{ready} of {len(docs)} ready. (This checklist is just for you and resets when you reload.)")

# ---------------------------------------------------------------- rules
with tab_rules:
    rules = n.get("instructions", [])
    if not rules:
        st.info("No extra instructions found.")
    for i, r in enumerate(rules):
        item_row(nid, r, f"r{i}")

# ---------------------------------------------------------------- ask
with tab_ask:
    st.markdown("<p class='nd-muted'>Answers come only from this notice, with the line they're based on.</p>",
                unsafe_allow_html=True)
    chat = api.get_chat_history(nid)
    for m in chat:
        if m["role"] == "user":
            st.chat_message("user").write(m.get("question", ""))
        else:
            with st.chat_message("assistant", avatar="📌"):
                st.write(m.get("answer", ""))
                if m.get("excerpt"):
                    st.markdown(quote(m["excerpt"], m.get("source_page")) + status_mark(m.get("status", "")),
                                unsafe_allow_html=True)

    quick = {
        "Explain in Hindi": "Explain this whole notice in simple Hindi (Devanagari), in 4-6 short sentences.",
        "Explain simply": "Explain this notice to me like I'm a first-year student, in 3-4 very simple sentences.",
        "What do I do first?": "What is the very first thing I should do, and by when?",
        "Which documents?": "Which documents do I need?",
        "Is there a fee?": "Is there any fee or payment mentioned?",
    }
    picked = st.pills("Quick questions", list(quick), key=f"pill_{nid}_{len(chat)}")
    question = st.chat_input("Ask about this notice, in English or Hindi…", key=f"chat_{nid}")
    if picked and not question:
        question = quick[picked]
    if question:
        with st.spinner("Looking through the notice…"):
            try:
                api.ask_notice(nid, question)
            except api.AnalysisError as exc:
                st.error(str(exc))
            else:
                st.rerun()
    if chat and st.button("Clear conversation"):
        api.clear_chat_history(nid)
        st.rerun()

# ---------------------------------------------------------------- details
with tab_info:
    total = meta.get("items_total") or 0
    c1, c2, c3 = st.columns(3)
    c1.metric("Facts found in the PDF", f"{meta.get('items_verified', 0)} / {total}")
    c2.metric("Pages", meta.get("total_pages", "–"))
    c3.metric("Time taken", f"{meta.get('duration_s', '–')} s")
    notes = []
    if meta.get("ocr_pages"):
        notes.append(f"Scanned pages read with OCR: {', '.join(map(str, meta['ocr_pages']))}.")
    if meta.get("vision_pages"):
        notes.append(f"Hard-to-read pages read by Gemini Vision: {', '.join(map(str, meta['vision_pages']))}. "
                     "Numbers on these pages are only marked as found if OCR agrees.")
    if meta.get("pages_relocated"):
        notes.append(f"{meta['pages_relocated']} wrong page number(s) were corrected automatically.")
    if meta.get("citations_repaired"):
        notes.append(f"{meta['citations_repaired']} unclear quote(s) were re-checked and fixed.")
    if meta.get("model"):
        notes.append(f"Read by {meta['model']}" + (f" on {fmt_date(meta['analysed_at'][:10])}."
                                                   if meta.get("analysed_at") else "."))
    for note in notes:
        st.markdown(f"- {note}")

    pdf = api.get_notice_pdf(nid)
    b1, b2, b3 = st.columns(3)
    if pdf:
        b1.download_button("Download the original PDF", pdf, file_name=meta.get("filename") or "notice.pdf",
                           mime="application/pdf", use_container_width=True)
        if b2.button("Analyse again", use_container_width=True):
            with st.spinner("Reading the notice again…"):
                try:
                    api.analyse_notice(pdf, api.load_profile(), filename=meta.get("filename", ""), force_refresh=True)
                    st.rerun()
                except api.AnalysisError as exc:
                    st.error(str(exc))
    with b3.popover("Delete this notice", use_container_width=True):
        st.write("This removes the notice, its to-do list and the saved PDF.")
        if st.button("Delete notice", type="primary", key="del_notice"):
            api.delete_notice(nid)
            st.session_state.pop("current_notice", None)
            st.toast("Notice deleted")
            st.rerun()
