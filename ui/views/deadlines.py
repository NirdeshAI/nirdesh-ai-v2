"""Every upcoming date across all saved notices."""

from __future__ import annotations

import calendar
from datetime import date

import streamlit as st

import backend_interface as api
from ui.components import empty_state, esc, open_notice, relative, status_mark, type_label

st.markdown("# My deadlines")
c_view, c_past = st.columns([0.5, 0.5], vertical_alignment="center")
view = c_view.segmented_control("View", ["List", "Calendar"], default="List", label_visibility="collapsed") or "List"
show_past = c_past.toggle("Show dates that have passed", value=False)
rows = api.get_upcoming_deadlines(include_past=show_past or view == "Calendar")

if not rows:
    empty_state("Nothing due", "When you analyse notices, every date you need to remember collects here.",
                "Read a notice", "ui/views/analyse.py")
    st.stop()

CAL_CSS = """
<style>
.nd-cal { display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; margin: 8px 0 18px; }
.nd-cal .hd { font-weight: 700; color: var(--muted); text-align: center; font-size: .85rem; padding: 4px 0; }
.nd-cal .c { min-height: 86px; background: #fff; border: 1px solid var(--line); border-radius: 8px;
  padding: 6px; font-size: .78rem; overflow: hidden; }
.nd-cal .c.out { background: transparent; border-color: transparent; }
.nd-cal .c.today { border: 2px solid var(--stamp); }
.nd-cal .n { font-weight: 700; font-size: .9rem; }
.nd-cal .ev { display: block; margin-top: 3px; padding: 2px 5px; border-radius: 4px; background: #E8EDFB;
  color: var(--stamp); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nd-cal .ev.soon { background: #FBE7E5; color: var(--red); }
.nd-cal .ev.past { background: #ECEFF5; color: var(--muted); }
@media (max-width: 640px) { .nd-cal .c { min-height: 58px; } .nd-cal .ev { font-size: 0; height: 6px; padding: 0; } }
</style>
"""


def month_calendar(all_rows: list[dict]) -> None:
    today = date.today()
    offset = st.session_state.setdefault("cal_offset", 0)
    y, m = divmod(today.year * 12 + today.month - 1 + offset, 12)
    m += 1
    b1, b2, b3, b4 = st.columns([0.14, 0.44, 0.14, 0.28], vertical_alignment="center")
    if b1.button("◀ Prev", use_container_width=True):
        st.session_state["cal_offset"] -= 1
        st.rerun()
    b2.markdown(f"<div class='nd-display' style='font-size:1.4rem;font-weight:700;text-align:center'>"
                f"{calendar.month_name[m]} {y}</div>", unsafe_allow_html=True)
    if b3.button("Next ▶", use_container_width=True):
        st.session_state["cal_offset"] += 1
        st.rerun()
    if offset and b4.button("Back to this month", use_container_width=True):
        st.session_state["cal_offset"] = 0
        st.rerun()

    by_day: dict[int, list[dict]] = {}
    for r in all_rows:
        d = date.fromisoformat(r["date"])
        if (d.year, d.month) == (y, m):
            by_day.setdefault(d.day, []).append(r)

    cells = [f"<div class='hd'>{name}</div>" for name in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]
    for week in calendar.Calendar(firstweekday=0).monthdayscalendar(y, m):
        for day in week:
            if day == 0:
                cells.append("<div class='c out'></div>")
                continue
            is_today = (y, m, day) == (today.year, today.month, today.day)
            evs = ""
            for r in by_day.get(day, []):
                cls = "past" if r["days_left"] < 0 else ("soon" if r["days_left"] <= 3 else "")
                evs += f"<span class='ev {cls}' title='{esc(r['text'])}'>{esc(r['text'])}</span>"
            cells.append(f"<div class='c {'today' if is_today else ''}'><div class='n'>{day}</div>{evs}</div>")
    st.markdown(CAL_CSS + f"<div class='nd-cal'>{''.join(cells)}</div>", unsafe_allow_html=True)

    month_rows = sorted((r for day in by_day.values() for r in day), key=lambda r: r["date"])
    if not month_rows:
        st.caption("No deadlines this month.")
    for i, r in enumerate(month_rows):
        c1, c2 = st.columns([0.8, 0.2], vertical_alignment="center")
        c1.markdown(f"**{date.fromisoformat(r['date']).strftime('%d %b')}**: {esc(r['text'])} "
                    f"<span class='nd-muted'>({esc(r['notice_title'][:45])})</span>", unsafe_allow_html=True)
        if c2.button("Open notice", key=f"cal_{i}_{r['notice_id'][:8]}", use_container_width=True):
            open_notice(r["notice_id"])


if view == "Calendar":
    month_calendar(rows)
    st.download_button("Add all dates to my calendar (.ics)", api.export_calendar_ics(),
                       file_name="nirdesh-deadlines.ics", mime="text/calendar", type="primary")
    st.stop()

groups = {"Overdue or passed": [], "This week": [], "Next 30 days": [], "Later": []}
for r in rows:
    d = r["days_left"]
    key = ("Overdue or passed" if d < 0 else "This week" if d <= 7 else "Next 30 days" if d <= 30 else "Later")
    groups[key].append(r)

for name, items in groups.items():
    if not items:
        continue
    st.markdown(f"### {name}")
    for i, r in enumerate(items):
        d = date.fromisoformat(r["date"])
        soon = 0 <= r["days_left"] <= 3
        progress = (f"{r['tasks_done']}/{r['tasks_total']} tasks done" if r["tasks_total"] else "")
        c1, c2 = st.columns([0.8, 0.2], vertical_alignment="center")
        c1.markdown(
            f"<div class='nd-dl'><div class='day {'soon' if soon else ''}'><b>{d.day}</b>"
            f"<span>{d.strftime('%b %Y')}</span></div><div>"
            f"<div style='font-weight:700'>{esc(r['text'])} {status_mark(r['status'])}</div>"
            f"<div class='nd-muted'>{type_label(r['notice_type'])} notice: {esc(r['notice_title'])}</div>"
            f"<div class='nd-muted'>{relative(r['date']).capitalize()}"
            + (f", {progress}" if progress else "") + "</div></div></div>",
            unsafe_allow_html=True,
        )
        if c2.button("Open notice", key=f"open_{name}_{i}_{r['notice_id'][:8]}", use_container_width=True):
            open_notice(r["notice_id"])

st.write("")
st.download_button("Add all dates to my calendar (.ics)", api.export_calendar_ics(),
                   file_name="nirdesh-deadlines.ics", mime="text/calendar", type="primary",
                   help="Works with Google Calendar, Apple Calendar and Outlook. Includes a reminder one day before.")
