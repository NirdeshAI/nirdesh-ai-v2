"""The people behind NIRDESH AI. Edit TEAM to add roles or profile links."""

from __future__ import annotations

import streamlit as st

from ui.components import esc

# role and link are optional: fill them in and they appear automatically.
TEAM = [
    {"name": "Tezas Gaur", "role": "", "link": ""},
    {"name": "Shiv Mishra", "role": "", "link": ""},
    {"name": "Hitu Jain", "role": "", "link": ""},
    {"name": "Tania Kumari", "role": "", "link": ""},
]

_CSS = """
<style>
.nd-team { margin: 8px 0 0; }
.nd-team h2 { font-size: 1.9rem; margin: 0 0 4px; }
.nd-team .sub { color: var(--muted); margin: 0 0 22px; }
.nd-team-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 18px; }
.nd-person { display: flex; flex-direction: column; align-items: center; text-align: center;
  padding: 22px 12px 18px; background: #fff; border: 1px solid var(--line); border-radius: 14px;
  text-decoration: none !important; color: var(--ink) !important; }
a.nd-person:hover { border-color: var(--stamp); }
a.nd-person:focus-visible { outline: 3px solid var(--hl); outline-offset: 2px; }
/* initials as a rubber stamp: double ring in stamp blue, slightly tilted */
.nd-stamp { width: 84px; height: 84px; border-radius: 50%; display: grid; place-items: center;
  border: 3px solid var(--stamp); box-shadow: inset 0 0 0 4px #fff, inset 0 0 0 6px var(--stamp);
  color: var(--stamp); font-family: 'Bricolage Grotesque', sans-serif; font-weight: 800;
  font-size: 1.6rem; letter-spacing: .02em; transform: rotate(-8deg); margin-bottom: 14px; }
.nd-person:nth-child(2n) .nd-stamp { transform: rotate(6deg); }
.nd-person .nm { font-weight: 700; font-size: 1.08rem; }
.nd-person .rl { color: var(--muted); font-size: .92rem; margin-top: 2px; }
</style>
"""


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper() if parts else "?"


def render(heading: str = "Meet our team", sub: str = "The people behind NIRDESH AI") -> None:
    cards = []
    for p in TEAM:
        inner = (f"<div class='nd-stamp' aria-hidden='true'>{esc(_initials(p['name']))}</div>"
                 f"<div class='nm'>{esc(p['name'])}</div>"
                 + (f"<div class='rl'>{esc(p['role'])}</div>" if p.get("role") else ""))
        if p.get("link"):
            cards.append(f"<a class='nd-person' href='{esc(p['link'])}' target='_blank' rel='noopener'>{inner}</a>")
        else:
            cards.append(f"<div class='nd-person'>{inner}</div>")
    st.markdown(
        _CSS + f"<section class='nd-team'><h2>{esc(heading)}</h2><p class='sub'>{esc(sub)}</p>"
        f"<div class='nd-team-grid'>{''.join(cards)}</div></section>",
        unsafe_allow_html=True,
    )
