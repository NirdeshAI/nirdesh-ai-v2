"""A built-in sample notice so first-time users can try the app in one tap."""

from __future__ import annotations

from datetime import date, timedelta

import pymupdf


def sample_notice_pdf() -> bytes:
    """A realistic 2-page scholarship circular with dates relative to today."""
    today = date.today()
    f = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731
    reg, sub, intv = today + timedelta(days=6), today + timedelta(days=14), today + timedelta(days=40)
    p1 = (
        "INSTITUTE OF ENGINEERING AND TECHNOLOGY\nOffice of the Dean, Student Welfare\n"
        f"Circular No. DSW/{today.year}/219                     Date: {f(today)}\n\n"
        f"Subject: Merit-cum-Means Scholarship {today.year}-{str(today.year + 1)[-2:]}\n\n"
        "Applications are invited from II year B.Tech students of CSE and IT branches for the "
        "Merit-cum-Means Scholarship.\n\n"
        "Students must have secured a minimum CGPA of 7.5 in the previous year.\n"
        "Family annual income should not exceed Rs. 6,00,000.\n"
        "The scholarship amount is Rs. 25,000 per year.\n"
    )
    p2 = (
        f"How to apply\n\nRegister on the scholarship portal by {f(reg)}.\n"
        f"Submit the printed application form at the DSW Office, Room 104, Admin Block, by {f(sub)}.\n"
        f"Interviews of shortlisted students will be held on {f(intv)}.\n\n"
        "Documents required\nIncome certificate issued by the Tehsildar.\n"
        "Attested copy of the previous year mark sheet.\nTwo passport size photographs.\n"
        "Bank passbook first page showing account number and IFSC.\n\n"
        "Incomplete applications will not be considered. Forms must be submitted in person only.\n"
        "For queries contact the DSW Office between 10 am and 4 pm."
    )
    doc = pymupdf.open()
    for text in (p1, p2):
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(60, 60, 540, 780), text, fontsize=11.5)
    data = doc.tobytes()
    doc.close()
    return data
