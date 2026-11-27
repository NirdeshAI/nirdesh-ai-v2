"""Visual identity: blue-ink circular on cool paper, with a highlighter for evidence."""

from __future__ import annotations

import streamlit as st

PAPER = "#F5F6F8"
INK = "#14213D"
STAMP = "#2B4BCE"
HIGHLIGHT = "#FFE45C"
OK = "#1C7C54"
REDPEN = "#C2362F"
MUTED = "#5B6478"

CSS = f"""
<style>

:root {{
  --paper:{PAPER}; --ink:{INK}; --stamp:{STAMP}; --hl:{HIGHLIGHT};
  --ok:{OK}; --red:{REDPEN}; --muted:{MUTED}; --line:#DADFE8;
}}
h1, h2, h3, h4, .nd-display {{
  font-family: 'Bricolage Grotesque', 'Atkinson Hyperlegible', sans-serif !important;
  color: var(--ink); letter-spacing: -0.015em;
}}
h1 {{ font-weight: 800 !important; }}
.block-container {{ max-width: 1080px; padding-top: 3.6rem; }}
[data-testid="stSidebar"] {{ border-right: 1px solid var(--line); }}

/* Buttons: primary is the rubber stamp */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 8px; border: 1.5px solid var(--ink); color: var(--ink);
  background: #fff; font-weight: 700;
}}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"],
.stDownloadButton > button[kind="primary"] {{
  background: var(--stamp); border-color: var(--stamp); color: #fff;
}}
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible {{
  outline: 3px solid var(--hl); outline-offset: 2px;
}}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 2px solid var(--line); }}
.stTabs [data-baseweb="tab"] {{ font-weight: 700; padding: 8px 14px; }}
.stTabs [aria-selected="true"] {{ color: var(--stamp) !important; }}

/* ---------- Hero: the answer first ---------- */
.nd-hero {{
  display: grid; grid-template-columns: 1fr auto; gap: 28px; align-items: end;
  padding: 28px 30px; background: #fff; border: 1.5px solid var(--ink); border-radius: 14px;
  margin-bottom: 18px;
}}
.nd-hero .kind {{ color: var(--muted); font-size: .95rem; margin-bottom: 6px; }}
.nd-hero h1 {{ font-size: 2.05rem; line-height: 1.12; margin: 0 0 10px; padding: 0; }}
.nd-hero .from {{ color: var(--muted); }}
.nd-verdict {{ display: inline-block; margin-top: 14px; font-weight: 700; font-size: 1.05rem;
  padding: 6px 12px; border-radius: 6px; }}
.nd-verdict.yes {{ background: #E2F3EA; color: var(--ok); }}
.nd-verdict.no {{ background: #FBE7E5; color: var(--red); }}
.nd-verdict.unknown {{ background: #ECEFF5; color: var(--ink); }}
.nd-count {{ text-align: right; min-width: 150px; }}
.nd-count .num {{ font-family: 'Bricolage Grotesque', sans-serif; font-weight: 800;
  font-size: 4.6rem; line-height: .9; color: var(--stamp); }}
.nd-count .num.urgent {{ color: var(--red); }}
.nd-count .lbl {{ color: var(--muted); font-size: .95rem; }}
@media (max-width: 720px) {{
  .nd-hero {{ grid-template-columns: 1fr; padding: 20px; }}
  .nd-count {{ text-align: left; }}
  .nd-hero h1 {{ font-size: 1.6rem; }}
}}

/* The signature: highlighter marks for evidence */
.nd-quote {{ font-size: .95rem; line-height: 1.7; color: var(--ink); margin: 6px 0 2px; }}
.nd-quote mark {{
  background: linear-gradient(104deg, rgba(255,228,92,0) 0.6%, var(--hl) 2.2%, var(--hl) 97%, rgba(255,228,92,0) 99.4%);
  padding: 1px 4px; border-radius: 3px; box-decoration-break: clone; -webkit-box-decoration-break: clone;
  color: var(--ink);
}}
.nd-quote .pg {{ color: var(--muted); font-size: .85rem; margin-left: 6px; white-space: nowrap; }}

/* Item rows */
.nd-item {{ padding: 12px 0 10px; border-bottom: 1px solid var(--line); }}
.nd-item:last-child {{ border-bottom: 0; }}
.nd-item .t {{ font-weight: 700; font-size: 1.04rem; }}
.nd-item .why {{ color: var(--muted); font-size: .93rem; margin-top: 2px; }}
.nd-mark {{ font-size: .82rem; font-weight: 700; white-space: nowrap; }}
.nd-mark.ok {{ color: var(--ok); }}
.nd-mark.chk {{ color: var(--red); border-bottom: 2px wavy var(--red); }}

.nd-date {{ display: inline-block; font-weight: 700; padding: 2px 8px; border-radius: 5px;
  background: #E8EDFB; color: var(--stamp); font-size: .88rem; margin-right: 6px; }}
.nd-date.soon {{ background: #FBE7E5; color: var(--red); }}
.nd-date.past {{ background: #ECEFF5; color: var(--muted); text-decoration: line-through; }}

.nd-points {{ margin: 0 0 8px; padding-left: 1.1rem; max-width: 70ch; }}
.nd-points li {{ margin: 4px 0; }}
.nd-summary {{ font-size: 1.08rem; line-height: 1.6; max-width: 70ch; }}
.nd-muted {{ color: var(--muted); }}

.nd-empty {{ padding: 30px; border: 2px dashed var(--line); border-radius: 14px; background: #fff; }}
.nd-empty h3 {{ margin-top: 0; }}

.nd-dl {{ display: grid; grid-template-columns: 92px 1fr; gap: 14px; padding: 14px 0;
  border-bottom: 1px solid var(--line); align-items: start; }}
.nd-dl .day {{ font-family: 'Bricolage Grotesque', sans-serif; text-align: center;
  border: 1.5px solid var(--ink); border-radius: 10px; padding: 6px 0; background: #fff; }}
.nd-dl .day b {{ display: block; font-size: 1.7rem; line-height: 1; }}
.nd-dl .day span {{ font-size: .8rem; color: var(--muted); }}
.nd-dl .day.soon {{ border-color: var(--red); color: var(--red); }}

@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
