"""All saved notices, searchable."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

import backend_interface as api
from ui.components import NOTICE_TYPES, date_chip, empty_state, esc, open_notice, type_label

st.markdown("# Saved notices")
items = api.get_history()
if not items:
    empty_state("No saved notices yet", "Every notice you analyse is kept here so you can reopen it any time.",
                "Read a notice", "ui/views/analyse.py")
    st.stop()

c1, c2 = st.columns([0.6, 0.4])
query = c1.text_input("Search", placeholder="Search by title or office", label_visibility="collapsed")
present = sorted({i.get("notice_type", "general") for i in items})
kinds = c2.multiselect("Type", present, format_func=type_label, placeholder="All types",
                       label_visibility="collapsed")

q = query.lower().strip()
shown = [i for i in items
         if (not q or q in i["title"].lower() or q in i["issuing_authority"].lower())
         and (not kinds or i.get("notice_type", "general") in kinds)]
st.caption(f"{len(shown)} of {len(items)} notices")

verdict_word = {"yes": "Applies to you", "no": "Not for you", "unknown": ""}
for i in shown:
    analysed = datetime.fromisoformat(i["analysed_at"]).strftime("%d %b %Y")
    done, total = i.get("done_count", 0), i["task_count"]
    left, right = st.columns([0.8, 0.2], vertical_alignment="center")
    left.markdown(
        f"<div class='nd-item'><div class='t'>{esc(i['title'])}</div>"
        f"<div class='nd-muted'>{type_label(i.get('notice_type'))}"
        + (f", {esc(i['issuing_authority'])}" if i["issuing_authority"] else "")
        + f". Added {analysed}. {done}/{total} tasks done."
        + (f" <b>{verdict_word[i.get('overall_applicability', 'unknown')]}</b>"
           if verdict_word.get(i.get("overall_applicability", "unknown")) else "")
        + f"</div><div style='margin-top:6px'>{date_chip(i.get('next_deadline')) if i.get('next_deadline') else ''}"
        "</div></div>",
        unsafe_allow_html=True,
    )
    if right.button("Open", key=f"h_{i['id']}", use_container_width=True):
        open_notice(i["id"])
