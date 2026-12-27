"""Couche visuelle : évolution premium de l'identité existante (bleu #1769aa,
marine #183b56, fonds #f7fafc / #edf3f8, rayon 0.5rem)."""
from __future__ import annotations

import html

import streamlit as st

PRIMARY = "#1769aa"
NAVY = "#183b56"
BG = "#f7fafc"
BG2 = "#edf3f8"

_CSS = f"""
<style>
:root {{ --att-primary:{PRIMARY}; --att-navy:{NAVY}; --att-bg:{BG}; --att-bg2:{BG2}; --att-border:#d6e2ec; --att-muted:#58718a; }}
.block-container {{ padding-top: 2rem; max-width: 1280px; }}
h1, h2, h3 {{ color: var(--att-navy); letter-spacing: -0.015em; }}
h1 {{ font-weight: 700; }}
[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #ffffff 0%, var(--att-bg2) 100%); }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: rgba(23,105,170,.10); border-left: 3px solid var(--att-primary); }}
[data-testid="stSidebarNav"] a:focus-visible {{ outline: 2px solid var(--att-primary); }}
[data-testid="stMetric"] {{ background:#fff; }}
[data-testid="stMetricValue"] {{ color: var(--att-navy); font-weight: 700; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background:#fff; transition: box-shadow .15s ease; }}
[data-testid="stVerticalBlockBorderWrapper"]:hover {{ box-shadow: 0 6px 18px rgba(24,59,86,.06); }}
.att-hero {{ display:flex; align-items:center; justify-content:space-between; gap:1rem; padding:1.1rem 1.3rem; margin-bottom:1rem;
  border:1px solid var(--att-border); border-radius:.75rem; background:linear-gradient(120deg,#fff 0%,var(--att-bg2) 100%); }}
.att-hero h2 {{ margin:0; font-size:1.25rem; }} .att-hero p {{ margin:.25rem 0 0; color:var(--att-muted); }}
.att-badge {{ display:inline-block; padding:.15rem .55rem; border-radius:999px; font-size:.75rem; font-weight:700;
  background:rgba(23,105,170,.1); color:var(--att-primary); border:1px solid rgba(23,105,170,.25); }}
.att-badge.green {{ background:#e8f5ee; color:#14532d; border-color:#b7e1c6; }}
.att-badge.red {{ background:#fdecec; color:#9b1c1c; border-color:#f3c0c0; }}
.att-badge.grey {{ background:#eef2f6; color:#475569; border-color:#d5dde6; }}
.att-empty {{ text-align:center; padding:2.2rem 1rem; border:1px dashed #c3d3e0; border-radius:.75rem; background:#fff; color:var(--att-muted); }}
.att-empty strong {{ display:block; color:var(--att-navy); font-size:1.05rem; margin-bottom:.3rem; }}
.att-user {{ padding:.6rem .7rem; border:1px solid var(--att-border); border-radius:.5rem; background:#fff; margin-bottom:.5rem; }}
.att-user b {{ color:var(--att-navy); display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.att-user span {{ color:var(--att-muted); font-size:.8rem; }}
.att-verify {{ border-radius:.9rem; padding:1.4rem 1.5rem; border:1px solid; margin: .5rem 0 1rem; }}
.att-verify.ok {{ background:#effaf3; border-color:#a7dcb9; color:#14532d; }}
.att-verify.bad {{ background:#fdf0f0; border-color:#f0b9b9; color:#8a1c1c; }}
.att-verify.neutral {{ background:#f3f6f9; border-color:#d5dde6; color:#334155; }}
.att-verify h3 {{ color:inherit; margin:0 0 .35rem; font-size:1.3rem; }}
.att-verify dl {{ display:grid; grid-template-columns:max-content 1fr; gap:.3rem 1rem; margin:.8rem 0 0; }}
.att-verify dt {{ font-weight:700; }} .att-verify dd {{ margin:0; }}
@media (max-width: 640px) {{ .block-container {{ padding: 1rem .8rem; }} .att-hero {{ flex-direction:column; align-items:flex-start; }} }}
</style>
"""


def apply_theme() -> None:
    st.html(_CSS)


def hero(title: str, text: str = "", badge: str = "") -> None:
    badge_html = f'<span class="att-badge">{html.escape(badge)}</span>' if badge else ""
    st.html(f'<div class="att-hero"><div><h2>{html.escape(title)}</h2><p>{html.escape(text)}</p></div>{badge_html}</div>')


def empty_state(title: str, text: str) -> None:
    st.html(f'<div class="att-empty"><strong>{html.escape(title)}</strong>{html.escape(text)}</div>')


def badge(text: str, tone: str = "") -> str:
    return f'<span class="att-badge {tone}">{html.escape(text)}</span>'
