"""MemoryMesh — temporal, conflict-aware engineering knowledge memory.

Run with:
    py -m streamlit run app.py
"""

from __future__ import annotations

import base64
import functools
import html
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memorymesh import HISTORICAL_STATUSES, __version__  # noqa: E402
from memorymesh.config import DEFAULT_PROJECT, DEMO_DIR  # noqa: E402
from memorymesh.db import connect, ensure_project, init_db  # noqa: E402
from memorymesh.demo_data import reset_database, seed_atlas, seed_demo  # noqa: E402
from memorymesh.events import last_seq, verify_chain  # noqa: E402
from memorymesh.export import graphify_payload  # noqa: E402
from memorymesh.extract import (  # noqa: E402
    extract_rule_based,
    extract_with_gemini,
    gemini_available,
)
from memorymesh.graph import (  # noqa: E402
    GRAPH_FILTER_LABELS,
    NODE_COLORS,
    graph_stats,
    project,
    project_subgraph,
    to_cytoscape,
)
from memorymesh.graphify import import_graphify  # noqa: E402
from memorymesh.ids import parse_scope  # noqa: E402
from memorymesh.models import CandidateFact, EvidenceIn  # noqa: E402
from memorymesh.policy import all_predicates  # noqa: E402
from memorymesh.query import (  # noqa: E402
    as_known_facts,
    as_of_facts,
    current_facts,
    entity_provenance,
    explain,
    fact_provenance,
    get_conflict,
    get_fact,
    list_conflicts,
    list_facts,
    recent_events,
    recent_ingestions,
    search,
    stats as memory_stats,
    timeline,
)
from memorymesh.repo.git_connector import fetch_github_metadata, parse_repo_source  # noqa: E402
from memorymesh.repo.ingestor import ingest_repository  # noqa: E402
from memorymesh.repo.preprocess import PreprocessConfig  # noqa: E402
from memorymesh.repo_query import (  # noqa: E402
    analyze_impact,
    ask_repository,
    compare_snapshots,
    list_repo_snapshots,
)
from memorymesh.store import (  # noqa: E402
    keep_conflict_unresolved,
    record_fact,
    resolve_conflict,
)

PROJECT = os.environ.get("MEMORYMESH_PROJECT", DEFAULT_PROJECT)
DB_FILE = Path(os.environ.get("MEMORYMESH_DB", ROOT / "data" / "memorymesh.db"))

st.set_page_config(
    page_title="MemoryMesh · Atlas",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="auto",
)

init_db(DB_FILE, project=PROJECT)

OUTCOME_COLORS = {
    "ADD": "#38bdf8",
    "SUPERSEDE": "#ff6ec7",
    "COEXIST": "#2dd4bf",
    "CONFLICT": "#ff6b63",
    "REJECT": "#f5a524",
    "DUPLICATE": "#a6b0c3",
}
STATUS_COLORS = {
    "asserted": "#ff6ec7",
    "confirmed": "#3dd68c",
    "contested": "#ff6b63",
    "superseded": "#a6b0c3",
    "retracted": "#f5a524",
    "expired": "#a6b0c3",
    "open": "#f5a524",
    "resolved": "#3dd68c",
    "dismissed": "#a6b0c3",
}
SEVERITY_COLORS = {"low": "#a6b0c3", "medium": "#f5a524", "high": "#ff6b63", "critical": "#ff6ec7"}


@functools.lru_cache(maxsize=2)
def helvetica_font_faces_css(compact: bool = False) -> str:
    """Build @font-face rules from the local helvetica-255 font directory."""

    font_dir = ROOT / "helvetica-255"
    specs = [
        ("helvetica-light-587ebe5a59211.ttf", "truetype", 300, "normal"),
        ("Helvetica.ttf", "truetype", 400, "normal"),
        ("Helvetica-Bold.ttf", "truetype", 700, "normal"),
    ]
    if not compact:
        specs.extend(
            [
                ("Helvetica-Oblique.ttf", "truetype", 400, "italic"),
                ("Helvetica-BoldOblique.ttf", "truetype", 700, "italic"),
            ]
        )
    rules: list[str] = []
    for filename, fmt, weight, style in specs:
        font_path = font_dir / filename
        if not font_path.exists():
            continue
        b64 = base64.b64encode(font_path.read_bytes()).decode("ascii")
        mime = "font/otf" if fmt == "opentype" else "font/ttf"
        rules.append(
            f"@font-face{{font-family:'MemoryMeshHelvetica';"
            f"src:url('data:{mime};base64,{b64}') format('{fmt}');"
            f"font-weight:{weight};font-style:{style};font-display:swap;}}"
        )
    return "\n".join(rules)


CSS_TEMPLATE = """
<style>
  __FONT_FACES__
  :root {
    --font-sans: 'MemoryMeshHelvetica', Helvetica, 'Helvetica Neue', Arial, sans-serif;
    --bg: #080a0f;
    --panel: rgba(17, 20, 29, 0.78);
    --panel-solid: #11141d;
    --panel-2: rgba(22, 26, 37, 0.84);
    --panel-3: rgba(29, 34, 48, 0.90);
    --line: rgba(255, 255, 255, 0.08);
    --line-strong: rgba(255, 255, 255, 0.14);
    --ink: #eef0f6;
    --ink-soft: #d5dbe8;
    --muted: #a6b0c3;
    --dim: #8f99ae;
    --pink: #ff4da6;
    --pink-bright: #ff6ec7;
    --pink-soft: #ffb3da;
    --pink-glow: rgba(255, 77, 166, 0.22);
    --blue: #38bdf8;
    --green: #3dd68c;
    --red: #f85149;
    --amber: #f5a524;
    --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
    --ease-in-out: cubic-bezier(0.77, 0, 0.175, 1);
  }
  ::selection { background: rgba(255, 77, 166, 0.30); color: #ffffff; }
  html, body, .stApp {
    background-color: var(--bg);
    background-image:
      radial-gradient(circle at 16% -6%, rgba(255, 77, 166, 0.11), transparent 38%),
      radial-gradient(circle at 88% 8%, rgba(56, 189, 248, 0.07), transparent 34%),
      radial-gradient(circle at 50% 108%, rgba(255, 77, 166, 0.07), transparent 42%);
    background-attachment: fixed;
    color: var(--ink);
    caret-color: var(--pink);
    font-family: var(--font-sans);
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
  }
  .stApp :not([data-testid="stIconMaterial"]):not([data-testid="stIconEmoji"]):not(.material-symbols-rounded):not(.material-icons):not([class*="material-symbols"]) {
    font-family: 'MemoryMeshHelvetica', Helvetica, Arial, sans-serif !important;
  }
  div[data-baseweb="popover"] *,
  div[data-baseweb="menu"] *,
  div[data-baseweb="tooltip"] *,
  [role="tooltip"] *,
  [data-testid="stTooltipContent"] *,
  ul[role="listbox"] * {
    font-family: 'MemoryMeshHelvetica', Helvetica, Arial, sans-serif !important;
  }
  /* Subtle optical blurry-edge frame around the viewport */
  .mm-edge-frame { position:fixed; inset:0; pointer-events:none; z-index:999990;
                   box-shadow:inset 0 0 68px rgba(5, 7, 12, 0.68), inset 0 0 24px rgba(255, 77, 166, 0.07); }
  .mm-edge-top, .mm-edge-bottom, .mm-edge-left, .mm-edge-right {
    position:fixed; pointer-events:none; z-index:999990;
    backdrop-filter:blur(7px); -webkit-backdrop-filter:blur(7px);
  }
  .mm-edge-top { top:0; left:0; right:0; height:32px;
                 mask-image:linear-gradient(to bottom, rgba(0,0,0,0.92), transparent);
                 -webkit-mask-image:linear-gradient(to bottom, rgba(0,0,0,0.92), transparent); }
  .mm-edge-bottom { bottom:0; left:0; right:0; height:38px;
                    mask-image:linear-gradient(to top, rgba(0,0,0,0.95), transparent);
                    -webkit-mask-image:linear-gradient(to top, rgba(0,0,0,0.95), transparent); }
  .mm-edge-left { top:0; bottom:0; left:0; width:18px;
                  mask-image:linear-gradient(to right, rgba(0,0,0,0.82), transparent);
                  -webkit-mask-image:linear-gradient(to right, rgba(0,0,0,0.82), transparent); }
  .mm-edge-right { top:0; bottom:0; right:0; width:22px;
                   mask-image:linear-gradient(to left, rgba(0,0,0,0.86), transparent);
                   -webkit-mask-image:linear-gradient(to left, rgba(0,0,0,0.86), transparent); }
  header[data-testid="stHeader"] { background:transparent !important; backdrop-filter:blur(8px); }
  .block-container { padding-top: 1.35rem; padding-bottom: 3.2rem; max-width: 1260px; }
  h1, h2, h3, h4, h5, h6 { letter-spacing: -0.022em; color: var(--ink); font-weight: 700; text-wrap: balance; }
  p, li, label, span, div { color: inherit; }
  a { color: var(--pink-bright); text-decoration: underline; text-decoration-color: rgba(255, 110, 199, 0.45);
      text-underline-offset: 3px; transition: color 150ms ease, text-decoration-color 150ms ease; }
  a:hover { color: var(--pink-soft); text-decoration-color: var(--pink-soft); }
  code, pre, kbd, .mono { font-family: 'MemoryMeshHelvetica', Helvetica, Arial, sans-serif !important;
                          letter-spacing: .01em; font-variant-numeric: tabular-nums; }
  :focus-visible { outline: 2px solid var(--pink) !important; outline-offset: 2px !important; }

  @keyframes mmReveal {
    from { opacity: 0; transform: translateY(6px); }
    to { opacity: 1; transform: translateY(0); }
  }
  @keyframes mmFade {
    from { opacity: 0; }
    to { opacity: 1; }
  }

  .mm-brand { display:flex; align-items:center; gap:11px; margin-bottom:2px; }
  .mm-mark { width:34px; height:34px; flex-shrink:0; border-radius:9px; background:rgba(255, 77, 166, 0.14);
             border:1px solid rgba(255, 77, 166, 0.42); color:var(--pink);
             box-shadow:0 4px 14px rgba(0, 0, 0, 0.36);
             display:flex; align-items:center; justify-content:center;
             transition: transform 180ms var(--ease-out), border-color 180ms ease; }
  .mm-brand-title { font-size:20px; font-weight:700; letter-spacing:-0.025em; color:var(--ink); line-height:1.1; }
  .mm-brand-sub { font-size:12px; letter-spacing:0.03em; color:var(--muted); text-transform:uppercase;
                  font-weight:600; margin-top:3px; }
  .mm-chip { display:inline-flex; align-items:center; gap:6px; padding:4px 11px; border-radius:999px;
             background:rgba(255, 77, 166, 0.12); color:var(--pink-soft); font-size:12px; font-weight:600;
             border:1px solid rgba(255, 77, 166, 0.34); box-shadow:0 2px 12px rgba(0, 0, 0, 0.28);
             white-space:nowrap; backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); }
  .status-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }
  .hero { border:1px solid var(--line); background:var(--panel); border-radius:12px;
          backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px);
          box-shadow:0 10px 32px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.06);
          padding:20px 24px; margin-bottom:20px; animation:mmReveal 220ms var(--ease-out) both; }
  .hero-inner { display:flex; justify-content:space-between; gap:20px; align-items:flex-start; flex-wrap:nowrap; }
  .hero h1 { font-size:27px; margin:0 0 6px 0; color:var(--ink); font-weight:700; }
  .hero p { margin:0; color:var(--muted); font-size:14px; max-width:66ch; line-height:1.55; font-weight:400; }
  .metric { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:13px 15px; min-height:86px;
            backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
            box-shadow:0 6px 20px rgba(0, 0, 0, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.04);
            transition: transform 180ms var(--ease-out), border-color 180ms ease, box-shadow 200ms ease; }
  .metric .val { font-size:25px; font-weight:700; color:var(--ink); line-height:1.15; font-variant-numeric:tabular-nums; }
  .metric .lab { font-size:12px; color:var(--muted); font-weight:700; text-transform:uppercase; letter-spacing:.05em; margin-top:4px; }
  .metric .sub { font-size:12.5px; color:var(--dim); margin-top:3px; font-weight:400; }
  .section-title { font-size:18px; font-weight:700; margin:26px 0 6px 0; color:var(--ink); letter-spacing:-.015em; }
  .section-sub { font-size:13.5px; color:var(--muted); margin:0 0 12px 0; max-width:68ch; line-height:1.5; }
  .mm-badge { display:inline-flex; align-items:center; padding:2px 9px; border-radius:999px; font-size:12px;
              font-weight:700; letter-spacing:.03em; text-transform:uppercase; white-space:nowrap; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:14px 16px; margin-bottom:10px;
          backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
          box-shadow:0 6px 22px rgba(0, 0, 0, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.04);
          transition: transform 180ms var(--ease-out), border-color 180ms ease, box-shadow 200ms ease; }
  .belief-subject { font-size:12px; text-transform:uppercase; letter-spacing:.08em; color:var(--pink-soft); font-weight:700; margin-bottom:8px; }
  .belief-row { display:flex; align-items:center; gap:8px; padding:7px 4px; border-bottom:1px solid var(--line); flex-wrap:wrap;
                transition: background-color 150ms ease; }
  .belief-row:last-child { border-bottom:none; }
  .belief-row.contested { background:rgba(248, 81, 73, 0.08); border:1px solid rgba(248, 81, 73, 0.28);
                          padding:7px 10px; border-radius:8px; margin:3px 0; }
  .belief-pred { font-size:13px; color:var(--muted); min-width:110px; }
  .belief-obj { font-size:14px; font-weight:700; color:var(--ink); }
  .scope { font-size:12px; color:var(--muted); background:var(--panel-3); border:1px solid var(--line);
           border-radius:999px; padding:2px 8px; font-variant-numeric:tabular-nums; }
  .outcome-card { border:1px solid rgba(255, 77, 166, 0.30); border-radius:10px;
                  background:var(--panel); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
                  box-shadow:0 6px 22px rgba(0, 0, 0, 0.22);
                  padding:14px 16px; margin:10px 0; animation:mmReveal 200ms var(--ease-out) both; }
  .outcome-head { display:flex; align-items:center; gap:9px; flex-wrap:wrap; }
  .outcome-title { font-size:15px; font-weight:700; color:var(--ink); }
  .outcome-reason { font-size:13.5px; color:var(--muted); margin-top:7px; line-height:1.5; max-width:68ch; }
  .outcome-detail { font-size:12.5px; color:var(--dim); margin-top:7px; font-variant-numeric:tabular-nums; }
  .fact-card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:13px 15px; margin-bottom:9px;
               backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
               box-shadow:0 4px 18px rgba(0, 0, 0, 0.20), inset 0 1px 0 rgba(255, 255, 255, 0.04);
               transition: transform 180ms var(--ease-out), border-color 180ms ease, box-shadow 200ms ease; }
  .fact-top { display:flex; align-items:center; gap:7px; flex-wrap:wrap; }
  .fact-subject { font-weight:700; font-size:14px; color:var(--ink); }
  .fact-pred { color:var(--muted); font-size:13px; }
  .fact-obj { font-weight:700; font-size:14px; color:var(--pink-soft); }
  .fact-meta { font-size:12.5px; color:var(--muted); margin-top:5px; line-height:1.55; max-width:72ch; font-variant-numeric:tabular-nums; }
  .fact-src { font-size:12.5px; color:var(--ink-soft); margin-top:5px; word-break:break-word; }
  .fact-src code { background:var(--panel-3); border:1px solid var(--line); padding:1px 6px; border-radius:5px; font-size:12px; color:var(--ink); }
  .conflict-side { border:1px solid rgba(248, 81, 73, 0.32); background:rgba(26, 16, 20, 0.78);
                   backdrop-filter:blur(10px); border-radius:9px; padding:11px 13px; margin:7px 0;
                   transition: transform 180ms var(--ease-out), border-color 180ms ease; }
  .conflict-side.win { border-color:rgba(61, 214, 140, 0.36); background:rgba(15, 25, 20, 0.78); }
  .tl { position:relative; margin-left:8px; padding-left:22px; border-left:2px solid rgba(255, 77, 166, 0.25); }
  .tl-item { position:relative; margin-bottom:14px; }
  .tl-dot { position:absolute; left:-29px; top:6px; width:13px; height:13px; border-radius:50%;
            border:2px solid var(--bg); box-shadow:0 2px 8px rgba(0, 0, 0, 0.45); }
  .tl-card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:12px 14px;
             backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
             transition: transform 180ms var(--ease-out), border-color 180ms ease, box-shadow 200ms ease; }
  .tl-date { font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; font-weight:600; font-variant-numeric:tabular-nums; }
  .tl-title { font-size:14px; font-weight:700; color:var(--ink); margin-top:3px; }
  .tl-src { font-size:12.5px; color:var(--muted); margin-top:5px; }
  .empty { border:1px dashed var(--line-strong); border-radius:10px; padding:16px; background:var(--panel);
           backdrop-filter:blur(10px); color:var(--muted); font-size:13.5px; max-width:70ch; }
  .sidebar-note { font-size:12.5px; color:var(--muted); line-height:1.5; }
  .time-axis { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:7px 0 2px 0; }
  .time-box { background:var(--panel-2); border:1px solid var(--line); border-radius:8px; padding:8px 10px; }
  .time-box .k { font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--dim); font-weight:700; }
  .time-box .v { font-size:12.5px; color:var(--ink); margin-top:2px; }
  .prov-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(185px,1fr)); gap:8px; margin:8px 0; }
  .prov-cell { background:var(--panel-2); border:1px solid var(--line); border-radius:8px; padding:8px 10px; }
  .prov-cell .k { font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--dim); font-weight:700; }
  .prov-cell .v { font-size:12.5px; color:var(--ink); margin-top:3px; word-break:break-word; }
  .rec-box { border:1px solid rgba(61, 214, 140, 0.35); background:rgba(61, 214, 140, 0.08); border-radius:9px; padding:11px 14px; margin:8px 0; }
  .rec-box.warn { border-color:rgba(245, 165, 36, 0.40); background:rgba(245, 165, 36, 0.08); }
  .conflict-tl { margin:8px 0 2px 0; border-left:2px solid rgba(255, 77, 166, 0.28); padding-left:16px; }
  .conflict-tl-item { position:relative; margin:0 0 9px 0; font-size:12.5px; color:var(--muted); }
  .conflict-tl-item::before { content:""; position:absolute; left:-21px; top:4px; width:8px; height:8px; border-radius:50%;
                              background:var(--pink); box-shadow:0 0 0 2px var(--bg); }
  div[data-testid="stSidebar"] { background:rgba(11, 13, 20, 0.84) !important; backdrop-filter:blur(18px);
                                 -webkit-backdrop-filter:blur(18px); border-right:1px solid var(--line); }
  div[data-testid="stSidebar"] .block-container { padding-top:1rem; }
  .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
             min-height:40px; border-radius:8px; font-weight:600; background:var(--panel-2);
             color:var(--ink); border:1px solid var(--line-strong);
             touch-action:manipulation; backdrop-filter:blur(10px);
             transition: transform 150ms var(--ease-out), border-color 160ms ease, background-color 160ms ease, box-shadow 180ms ease; }
  .stButton > button:disabled, .stDownloadButton > button:disabled, .stFormSubmitButton > button:disabled {
             opacity:0.48; cursor:not-allowed; }
  .stButton > button:active, .stDownloadButton > button:active, .stFormSubmitButton > button:active {
             transform: scale(0.97); }
  .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
             background:var(--pink); border-color:var(--pink); color:#190410; font-weight:700;
             box-shadow:0 4px 14px rgba(0, 0, 0, 0.38); }
  div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
             background:var(--panel-2) !important; border-color:var(--line) !important; color:var(--ink) !important;
             border-radius:8px !important; transition: border-color 160ms ease, box-shadow 160ms ease; }
  div[data-baseweb="input"]:focus-within, div[data-baseweb="textarea"]:focus-within, div[data-baseweb="select"] > div:focus-within {
             border-color:rgba(255, 77, 166, 0.65) !important; box-shadow:0 0 0 2px rgba(255, 77, 166, 0.16) !important; }
  .stTextInput input, .stTextArea textarea, .stNumberInput input, .stDateInput input {
             color:var(--ink) !important; background:transparent !important; }
  div[data-baseweb="popover"] > div, div[data-baseweb="menu"], ul[role="listbox"] {
             background:rgba(18, 22, 32, 0.94) !important; backdrop-filter:blur(16px) !important;
             color:var(--ink) !important; border-color:var(--line-strong) !important; border-radius:8px !important; }
  ul[role="listbox"] li { color:var(--ink) !important; transition: background-color 140ms ease; }
  button[data-baseweb="tab"] { color:var(--muted); font-weight:600; transition: color 150ms ease; }
  button[data-baseweb="tab"][aria-selected="true"] { color:var(--pink-soft) !important; }
  div[data-baseweb="tab-highlight"] { background:var(--pink) !important; }
  div[data-baseweb="tab-border"] { background:var(--line); }
  details { border-radius:9px !important; background:var(--panel); backdrop-filter:blur(12px);
            border-color:var(--line) !important; transition: border-color 180ms ease; }
  summary { color:var(--ink) !important; }
  div[data-testid="stAlert"] { background:var(--panel-2); backdrop-filter:blur(12px);
                               color:var(--ink); border:1px solid var(--line); border-radius:9px; }
  hr { border-color:var(--line); }
  ::-webkit-scrollbar { width:9px; height:9px; }
  ::-webkit-scrollbar-track { background:var(--bg); }
  ::-webkit-scrollbar-thumb { background:#2a3142; border-radius:999px; }
  ::-webkit-scrollbar-thumb:hover { background:rgba(255, 77, 166, 0.55); }

  @media (hover: hover) and (pointer: fine) {
    .metric:hover, .card:hover, .fact-card:hover, .tl-card:hover {
      transform: translateY(-2px);
      border-color: rgba(255, 77, 166, 0.34);
      box-shadow: 0 10px 28px rgba(0, 0, 0, 0.34);
    }
    .mm-brand:hover .mm-mark {
      transform: scale(1.05);
      border-color: rgba(255, 77, 166, 0.65);
    }
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
      border-color: rgba(255, 77, 166, 0.55);
      color: var(--pink-soft);
      background: rgba(255, 77, 166, 0.10);
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.32);
    }
    .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {
      background: var(--pink-bright);
      border-color: var(--pink-bright);
      color: #190410;
      box-shadow: 0 6px 18px rgba(0, 0, 0, 0.42);
    }
  }
  @media (max-width: 768px) {
    .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 1rem; }
    .hero { padding: 16px 18px; }
    .hero-inner { flex-wrap: wrap; gap: 12px; }
    .hero h1 { font-size: 23px; }
    .time-axis { grid-template-columns: 1fr; }
    .mm-edge-left, .mm-edge-right { width: 10px; }
  }
  @media (pointer: coarse) {
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button,
    button[data-baseweb="tab"] { min-height: 44px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .hero, .outcome-card {
      animation: mmFade 160ms ease both !important;
      transform: none !important;
    }
    .metric, .card, .fact-card, .tl-card, .stButton > button, .stDownloadButton > button {
      transition: opacity 150ms ease, border-color 150ms ease, background-color 150ms ease !important;
    }
  }
</style>
<div class="mm-edge-frame" aria-hidden="true"></div>
<div class="mm-edge-top" aria-hidden="true"></div>
<div class="mm-edge-bottom" aria-hidden="true"></div>
<div class="mm-edge-left" aria-hidden="true"></div>
<div class="mm-edge-right" aria-hidden="true"></div>
"""

st.markdown(
    CSS_TEMPLATE.replace("__FONT_FACES__", helvetica_font_faces_css(compact=False)),
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def html_block(markup: str) -> str:
    """Strip leading indentation and blank lines so CommonMark never renders HTML as code."""

    return "\n".join(line.lstrip() for line in markup.splitlines() if line.strip())


def badge(text: str, color: str) -> str:
    return (
        f'<span class="mm-badge" style="background:{color}18;color:{color};'
        f'border:1px solid {color}40">{esc(text)}</span>'
    )


def status_badge(status: str) -> str:
    return badge(status, STATUS_COLORS.get(status, "#a6b0c3"))


def outcome_badge(outcome: str) -> str:
    return badge(outcome, OUTCOME_COLORS.get(outcome, "#a6b0c3"))


def metric(label: str, value, sub: str = "") -> str:
    return (
        f'<div class="metric"><div class="val">{esc(value)}</div>'
        f'<div class="lab">{esc(label)}</div><div class="sub">{esc(sub)}</div></div>'
    )


def open_conn():
    return connect(DB_FILE)


def db_counts() -> dict:
    conn = open_conn()
    try:
        return memory_stats(conn, PROJECT)
    finally:
        conn.close()


def scope_text(scope: dict) -> str:
    if not scope:
        return "global"
    return " · ".join(f"{key}={value}" for key, value in scope.items())


def fact_card(fact: dict, show_evidence: bool = True, key_prefix: str = "fact") -> None:
    status = fact.get("status", "asserted")
    st.markdown(
        html_block(
            f"""
            <div class="fact-card">
              <div class="fact-top">
                <span class="fact-subject">{esc(fact.get('subject_label'))}</span>
                <span class="fact-pred">{esc(fact.get('predicate_label'))}</span>
                <span class="fact-obj">{esc(fact.get('object_label'))}</span>
                {status_badge(status)}
                <span class="scope">{esc(scope_text(fact.get('scope') or {}))}</span>
              </div>
              <div class="fact-meta">
                <span class="mono">{esc(fact.get('fact_id'))}</span> ·
                confidence {float(fact.get('confidence') or 0):.2f} ·
                valid {esc(fact.get('valid_from'))} → {esc(fact.get('valid_to') or 'open')} ·
                evidence {int(fact.get('evidence_count') or 0)}
              </div>
              <div class="fact-src">Sources: {', '.join(f'<code>{esc(s)}</code>' for s in fact.get('sources', [])) or '—'}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    if show_evidence and fact.get("evidence"):
        with st.expander(f"Evidence for {fact.get('subject_label')} {fact.get('predicate_label')}", expanded=False):
            for item in fact["evidence"]:
                st.markdown(
                    f"**{esc(item.get('source_uri'))}**  \n"
                    f"<span class='mono' style='font-size:12px;color:var(--muted)'>"
                    f"{esc(item.get('source_kind'))} · {esc(item.get('trust_level'))} · "
                    f"captured {esc(item.get('captured_at'))}</span>",
                    unsafe_allow_html=True,
                )
                if item.get("excerpt"):
                    st.caption(item["excerpt"])
                if item.get("source_location"):
                    st.caption(f"Location: {item['source_location']}")


def render_outcome(result: dict) -> None:
    color = OUTCOME_COLORS.get(result.get("outcome", ""), "#334155")
    details = []
    if result.get("fact_id"):
        details.append(f"fact {result['fact_id']}")
    if result.get("conflict_id"):
        details.append(f"conflict {result['conflict_id']}")
    if result.get("superseded_fact_ids"):
        details.append(f"superseded {len(result['superseded_fact_ids'])} fact(s)")
    if result.get("evidence_count"):
        details.append(f"{result['evidence_count']} evidence record(s)")
    if result.get("duplicate"):
        details.append("idempotent duplicate — no new write")
    suggestion = ""
    if result.get("suggested_winner"):
        suggestion = (
            f"<div class='outcome-detail'>Arbitration suggests {esc(result['suggested_winner'])} — "
            f"{esc(result.get('suggestion_reason') or '')}</div>"
        )
    st.markdown(
        html_block(
            f"""
            <div class="outcome-card" style="border-color:{color}55;background:rgba(17,20,29,0.84)">
              <div class="outcome-head">{outcome_badge(result.get('outcome',''))}
                <span class="outcome-title">{esc(result.get('outcome'))}</span>
                {badge('duplicate', '#8b949e') if result.get('duplicate') else ''}</div>
              <div class="outcome-reason">{esc(result.get('reason'))}</div>
              <div class="outcome-detail">{esc(' · '.join(details))}</div>
              {suggestion}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def render_evidence_list(fact: dict, key: str) -> None:
    if not fact.get("evidence"):
        st.caption("No evidence attached.")
        return
    for i, item in enumerate(fact["evidence"]):
        st.markdown(
            f"**{esc(item.get('source_uri'))}**  \n"
            f"<span class='mono' style='font-size:12px;color:var(--muted)'>"
            f"{esc(item.get('source_kind'))} · trust {esc(item.get('trust_level'))} · "
            f"{esc(item.get('captured_at'))}</span>",
            unsafe_allow_html=True,
        )
        if item.get("excerpt"):
            st.caption(item["excerpt"])


def fmt_ts(ts: str | None) -> str:
    if not ts:
        return "—"
    text = str(ts).strip()
    if len(text) >= 16 and "T" in text:
        return f"{text[:10]} {text[11:16]} UTC"
    return text[:10] if len(text) >= 10 else text


def time_axes_html(fact: dict, prov: dict | None = None) -> str:
    """Two explicit axes: world time and MemoryMesh transaction time."""

    valid_end = fact.get("valid_to") or "open"
    valid_note = f"{esc(fact.get('valid_from') or '—')} → {esc(valid_end)}"
    if fact.get("status") == "superseded" and fact.get("valid_to"):
        valid_note += " (superseded)"
    elif fact.get("status") == "retracted":
        valid_note += " (retracted)"
    learned = fmt_ts(fact.get("recorded_at"))
    superseded = fmt_ts(fact.get("superseded_at")) if fact.get("superseded_at") else None
    transaction_note = f"entered {esc(learned)}"
    if superseded:
        transaction_note += f" · superseded {esc(superseded)}"
    return html_block(
        f"""
        <div class="time-axis">
          <div class="time-box"><div class="k">Valid time · when true in the world</div>
            <div class="v">{valid_note}</div></div>
          <div class="time-box"><div class="k">Transaction time · when MemoryMesh recorded it</div>
            <div class="v">{transaction_note}</div></div>
        </div>
        """
    )


def render_provenance(conn, fact_id: str, key_prefix: str = "prov") -> None:
    """Render the complete source-to-belief trace for one fact."""

    prov = fact_provenance(conn, fact_id)
    if not prov:
        st.caption("No provenance found for this fact.")
        return
    fact = prov["fact"]
    decision = prov["arbitration"]
    conflict_info = decision.get("conflict") or {}
    source_uris = [item["source_uri"] for item in prov["sources"] if item.get("source_uri")]
    cells = [
        ("Original document / source", ", ".join(source_uris) or "Not recorded"),
        ("Source date", prov["source_date"] or "Not recorded"),
        ("Entered MemoryMesh", fmt_ts(prov.get("recorded_at"))),
        ("Status", fact.get("status", "—")),
        (
            "Confidence / source authority",
            f"{float(fact.get('confidence') or 0):.2f} / {float(fact.get('authority') or 0):.2f}",
        ),
        ("Extracted claim", prov["extracted_claim"] or "—"),
        (
            "Entity & context",
            f"{fact.get('subject_label')} · {fact.get('predicate_label')} → "
            f"{fact.get('object_label')} · {scope_text(fact.get('scope') or {})}",
        ),
        ("Conflict", fact.get("conflict_id") or conflict_info.get("conflict_id") or "none"),
    ]
    grid = "".join(
        f"<div class='prov-cell'><div class='k'>{esc(key)}</div><div class='v'>{esc(value)}</div></div>"
        for key, value in cells
    )
    st.markdown(f"<div class='prov-grid'>{grid}</div>", unsafe_allow_html=True)
    st.markdown(time_axes_html(fact), unsafe_allow_html=True)

    decision_class = "rec-box warn" if fact.get("status") == "contested" else "rec-box"
    method = decision.get("resolution_method")
    resolved_at = decision.get("resolved_at")
    resolution_meta = ""
    if method or resolved_at:
        resolution_meta = (
            f"<div style='font-size:12px;color:var(--dim);margin-top:5px'>"
            f"method: {esc(method or 'unspecified')}"
            + (f" · resolved: {esc(fmt_ts(resolved_at))}" if resolved_at else "")
            + "</div>"
        )
    st.markdown(
        html_block(
            f"""
            <div class="{decision_class}">
              <div style="font-size:13px;font-weight:700;color:var(--ink)">{esc(decision.get('decision'))}</div>
              <div style="font-size:13px;color:var(--muted);margin-top:4px;line-height:1.55;max-width:68ch">{esc(decision.get('reason'))}</div>
              {resolution_meta}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    st.markdown("**Evidence & original sources**")
    if not prov["sources"]:
        st.caption("No evidence attached.")
    for item in prov["sources"]:
        source_date_txt = (
            f" · source date {esc(item['source_date'])}" if item.get("source_date") else ""
        )
        hash_txt = (
            f" · hash {esc(item['content_hash'][:12])}" if item.get("content_hash") else ""
        )
        actor_txt = f" · actor {esc(item['actor'])}" if item.get("actor") else ""
        st.markdown(
            f"**{esc(item.get('source_uri'))}**  \n"
            f"<span class='mono' style='font-size:12px;color:var(--muted)'>"
            f"{esc(item.get('source_kind'))} · {esc(item.get('source_location') or 'no location')}"
            f"{source_date_txt} · captured {esc(fmt_ts(item.get('captured_at')))} · "
            f"trust {esc(item.get('trust_level'))}{actor_txt}{hash_txt}</span>",
            unsafe_allow_html=True,
        )
        if item.get("excerpt"):
            st.caption(f"“{item['excerpt']}”")

    st.markdown("**Related historical & competing claims**")
    related = prov.get("related_history") or []
    if not related:
        st.caption("No other versions or competing claims recorded.")
    else:
        rows = [
            {
                "relation": item.get("relation_to_fact", "same context"),
                "statement": item["statement"],
                "status": item["status"],
                "valid_from": item["valid_from"],
                "valid_to": item["valid_to"] or "open",
                "recorded_at": fmt_ts(item.get("recorded_at")),
                "fact_id": item["fact_id"],
            }
            for item in related
        ]
        render_table(
            rows,
            [
                ("relation", "Link"),
                ("statement", "Claim"),
                ("status", "Status"),
                ("valid_from", "Valid from"),
                ("valid_to", "Valid to"),
                ("recorded_at", "Entered MemoryMesh"),
                ("fact_id", "Fact"),
            ],
        )

    if prov.get("events"):
        with st.expander(f"Audit events for {fact_id}", expanded=False):
            for event in prov["events"]:
                st.markdown(
                    f"**#{event['seq']} {event['event_type']}** · {esc(fmt_ts(event['recorded_at']))} · "
                    f"{esc(event.get('actor') or 'system')}  \n"
                    f"`{json.dumps(event['payload'], ensure_ascii=False)}`"
                )


def provenance_expander(conn, fact_id: str, label: str, key_prefix: str = "prov") -> None:
    with st.expander(f"Source provenance & history · {label}", expanded=False):
        render_provenance(conn, fact_id, key_prefix=key_prefix)


def render_entity_provenance(conn, project_id: str, entity_id: str) -> None:
    """Render connected claims, evidence, conflicts, and history for an entity node."""

    data = entity_provenance(conn, project_id, entity_id)
    if not data:
        st.caption("No entity record found for this node (literal value).")
        return
    entity = data["entity"]
    aliases = ", ".join(a["alias"] for a in entity.get("aliases") or []) or "none"
    cells = [
        ("Entity", entity["label"]),
        ("Type", entity["entity_type"]),
        ("Status", entity["status"]),
        ("Created", fmt_ts(entity.get("created_at"))),
        ("Aliases", aliases),
        ("Total claims", f"{len(data['current_facts'])} current · {len(data['historical_facts'])} historical"),
    ]
    grid = "".join(
        f"<div class='prov-cell'><div class='k'>{esc(key)}</div><div class='v'>{esc(value)}</div></div>"
        for key, value in cells
    )
    st.markdown(f"<div class='prov-grid'>{grid}</div>", unsafe_allow_html=True)

    st.markdown("**Claim history for this entity**")
    rows = [
        {
            "statement": f["statement"],
            "status": f["status"],
            "valid_from": f["valid_from"],
            "valid_to": f["valid_to"] or "open",
            "recorded_at": fmt_ts(f.get("recorded_at")),
            "sources": ", ".join(f.get("sources") or []),
            "fact_id": f["fact_id"],
        }
        for f in data["facts"]
    ]
    render_table(
        rows,
        [
            ("statement", "Claim"),
            ("status", "Status"),
            ("valid_from", "Valid from"),
            ("valid_to", "Valid to"),
            ("recorded_at", "Entered MemoryMesh"),
            ("sources", "Sources"),
            ("fact_id", "Fact"),
        ],
    )

    st.markdown("**Evidence attached across claims**")
    if not data["evidence"]:
        st.caption("No evidence records.")
    for item in data["evidence"]:
        sdate = f" · source date {esc(item['source_date'])}" if item.get("source_date") else ""
        st.markdown(
            f"**{esc(item.get('source_uri'))}**  \n"
            f"<span class='mono' style='font-size:12px;color:var(--muted)'>"
            f"{esc(item.get('source_kind'))} · {esc(item.get('source_location') or 'no location')}"
            f"{sdate} · trust {esc(item.get('trust_level'))}</span>",
            unsafe_allow_html=True,
        )
        if item.get("excerpt"):
            st.caption(f"“{item['excerpt']}”")

    if data.get("conflicts"):
        st.markdown("**Associated conflicts**")
        for c in data["conflicts"]:
            st.caption(
                f"{c['conflict_id']} · {c['subject_label']} {c['predicate_label']} · "
                f"status: {c['status']} · severity: {c['severity']}"
            )

    if data.get("events"):
        with st.expander(f"Audit events for {entity['label']}", expanded=False):
            for ev in data["events"]:
                st.markdown(
                    f"**#{ev['seq']} {ev['event_type']}** ({ev['aggregate_type']}) · "
                    f"{esc(fmt_ts(ev['recorded_at']))} · {esc(ev.get('actor') or 'system')}  \n"
                    f"`{json.dumps(ev['payload'], ensure_ascii=False)}`"
                )


def graph_html(graph, height: int = 650) -> str:
    cytoscape_js = ""
    asset = ROOT / "assets" / "cytoscape.min.js"
    if asset.exists():
        cytoscape_js = asset.read_text(encoding="utf-8")
    elements = to_cytoscape(graph)
    elements_json = json.dumps({"nodes": elements["nodes"], "edges": elements["edges"]}, ensure_ascii=False)
    elements_json = elements_json.replace("</", "<\\/")
    font_faces = helvetica_font_faces_css(compact=True)
    template = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<style>
  __FONT_FACES__
  :root {
    --font-sans: 'MemoryMeshHelvetica', Helvetica, 'Helvetica Neue', Arial, sans-serif;
    --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
  }
  ::selection { background:rgba(255, 77, 166, 0.30); color:#ffffff; }
  html, body {
    margin:0; padding:0; overflow:hidden; background:#07090e; color-scheme:dark;
    font-family:var(--font-sans); color:#eef0f6; -webkit-font-smoothing:antialiased;
  }
  * { font-family:var(--font-sans); box-sizing:border-box; }
  :focus-visible { outline:2px solid #ff4da6; outline-offset:2px; }
  ::-webkit-scrollbar { width:7px; height:7px; }
  ::-webkit-scrollbar-track { background:rgba(10, 13, 20, 0.6); border-radius:999px; }
  ::-webkit-scrollbar-thumb { background:rgba(255, 255, 255, 0.16); border-radius:999px; }
  ::-webkit-scrollbar-thumb:hover { background:rgba(255, 77, 166, 0.55); }
  #wrap {
    position:relative; width:100%; height:__HEIGHT__px; border-radius:12px; overflow:hidden;
    border:1px solid rgba(255, 255, 255, 0.08);
    background-color:#07090e;
    background-image:
      radial-gradient(circle at 50% 45%, rgba(255, 77, 166, 0.07), transparent 58%),
      radial-gradient(rgba(255, 255, 255, 0.065) 1px, transparent 1px);
    background-size: 100% 100%, 24px 24px;
    box-shadow: inset 0 0 64px rgba(3, 5, 10, 0.82);
  }
  #cy { width:100%; height:100%; }
  /* Soft Obsidian-like blurred edge vignette around the graph canvas */
  #vignette {
    position:absolute; inset:0; pointer-events:none; z-index:2;
    backdrop-filter:blur(5px); -webkit-backdrop-filter:blur(5px);
    mask-image:radial-gradient(ellipse 88% 85% at 50% 50%, transparent 72%, rgba(0,0,0,0.88) 100%);
    -webkit-mask-image:radial-gradient(ellipse 88% 85% at 50% 50%, transparent 72%, rgba(0,0,0,0.88) 100%);
    box-shadow:inset 0 0 46px rgba(5, 7, 12, 0.78);
  }
  #toolbar {
    position:absolute; left:14px; top:14px; z-index:5;
    display:flex; align-items:center; gap:6px;
    background:rgba(15, 18, 27, 0.76); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
    border:1px solid rgba(255, 255, 255, 0.09); border-radius:999px; padding:5px 8px;
    box-shadow:0 8px 24px rgba(0, 0, 0, 0.36);
  }
  #search {
    background:rgba(255, 255, 255, 0.04); border:1px solid rgba(255, 255, 255, 0.08);
    border-radius:999px; color:#eceef4; font-size:12px; padding:4px 10px; width:148px; outline:none;
    transition:border-color 150ms ease, box-shadow 150ms ease;
  }
  #search:focus { border-color:rgba(255, 77, 166, 0.65); box-shadow:0 0 0 2px rgba(255, 77, 166, 0.16); }
  #search::placeholder { color:#8f99ae; }
  .tb-btn {
    min-height:28px; background:rgba(255, 255, 255, 0.04); border:1px solid rgba(255, 255, 255, 0.10);
    color:#d5dbe8; border-radius:999px; padding:4px 11px; font-size:11.5px; font-weight:600;
    touch-action:manipulation; cursor:pointer;
    transition:transform 140ms var(--ease-out), border-color 150ms ease, background-color 150ms ease, color 150ms ease;
  }
  .tb-btn:hover { border-color:rgba(255, 77, 166, 0.55); color:#ffb3da; background:rgba(255, 77, 166, 0.12); }
  .tb-btn:active { transform:scale(0.96); }
  .tb-btn.active { border-color:rgba(255, 77, 166, 0.65); color:#ff6ec7; background:rgba(255, 77, 166, 0.15); }
  #legend {
    position:absolute; left:14px; bottom:14px; z-index:5;
    background:rgba(15, 18, 27, 0.76); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
    border:1px solid rgba(255, 255, 255, 0.09); border-radius:10px; padding:9px 13px;
    font-size:11.5px; color:#9da6b8; line-height:1.75; box-shadow:0 8px 24px rgba(0, 0, 0, 0.34);
  }
  #info {
    position:absolute; right:14px; top:14px; z-index:6; width:344px; max-height:490px; overflow:auto;
    background:rgba(15, 18, 27, 0.84); backdrop-filter:blur(18px); -webkit-backdrop-filter:blur(18px);
    border:1px solid rgba(255, 77, 166, 0.28); border-radius:12px; padding:13px 15px;
    font-size:12px; color:#cfd6e4; line-height:1.55;
    box-shadow:0 14px 36px rgba(0, 0, 0, 0.48), 0 0 24px rgba(255, 77, 166, 0.08);
    opacity:0; transform:translateY(-6px) scale(0.98); pointer-events:none;
    transition:opacity 180ms var(--ease-out), transform 180ms var(--ease-out);
  }
  #info.open { opacity:1; transform:translateY(0) scale(1); pointer-events:auto; }
  #info-close {
    float:right; background:transparent; border:none; color:#9da6b8; font-size:15px;
    cursor:pointer; line-height:1; padding:0 2px;
  }
  #info-close:hover { color:#ff6ec7; }
  #info b { color:#eceef4; }
  #info .ev, #info .hist { border-top:1px solid rgba(255, 255, 255, 0.08); margin-top:7px; padding-top:7px; }
  #info .lbl { color:#8f99ae; text-transform:uppercase; letter-spacing:.06em; font-size:11px; font-weight:700; }
  #info code { background:rgba(255, 255, 255, 0.06); border:1px solid rgba(255, 255, 255, 0.09); border-radius:4px; padding:0 5px; color:#ffb3da; }
  .dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px; }
  .line-sw { display:inline-block; width:16px; height:0; vertical-align:middle; margin-right:5px; }
  .tag { display:inline-block; padding:1px 7px; border-radius:999px; border:1px solid rgba(255, 255, 255, 0.14); font-size:11px; margin-right:4px; text-transform:uppercase; font-weight:700; }
  @media (max-width: 640px) {
    #toolbar { right:10px; left:10px; flex-wrap:wrap; border-radius:12px; }
    #search { flex:1 1 120px; width:auto; min-height:36px; }
    .tb-btn { min-height:36px; padding:6px 12px; }
    #info { left:10px; right:10px; top:auto; bottom:10px; width:auto; max-height:56%; }
    #legend { display:none; }
  }
</style>
</head>
<body>
<div id="wrap">
  <div id="cy"></div>
  <div id="vignette" aria-hidden="true"></div>
  <div id="toolbar" role="toolbar" aria-label="Knowledge graph controls">
    <input id="search" type="search" aria-label="Filter graph nodes" placeholder="Filter graph nodes..." autocomplete="off"/>
    <button type="button" class="tb-btn" id="btn-fit" title="Fit graph to view">Fit</button>
    <button type="button" class="tb-btn" id="btn-relax" title="Re-run Obsidian force layout">Re-layout</button>
    <button type="button" class="tb-btn" id="btn-labels" title="Toggle all relationship labels">Labels</button>
  </div>
  <div id="legend">
    <div>
      <span class="dot" style="background:#ff4da6"></span>service &nbsp;
      <span class="dot" style="background:#3dd68c"></span>technology &nbsp;
      <span class="dot" style="background:#38bdf8"></span>code &nbsp;
      <span class="dot" style="background:#f5a524"></span>team &nbsp;
      <span class="dot" style="background:#ff7ac3"></span>concept
    </div>
    <div>
      <span class="line-sw" style="border-top:2px solid #ff66b5"></span>current &nbsp;
      <span class="line-sw" style="border-top:2px dashed #f85149"></span>contested &nbsp;
      <span class="line-sw" style="border-top:2px dotted #64748b"></span>superseded / historical &nbsp;
      <span class="line-sw" style="border-top:2px dotted #d29922"></span>retracted
    </div>
    <div style="color:#8f99ae">Hover a node to focus neighbors · Click any node or edge for provenance</div>
  </div>
  <div id="info" role="region" aria-label="Selected graph item details"><button type="button" id="info-close" aria-label="Close details" title="Close">×</button><div id="info-body"></div></div>
</div>
<script>__CYTOSCAPE__</script>
<script>
const elements = __ELEMENTS__;
let showEdgeLabels = false;
const layoutOpts = {
  name: 'cose',
  animate: 'end',
  animationDuration: 420,
  animationEasing: 'cubic-bezier(0.23, 1, 0.32, 1)',
  padding: 105,
  componentSpacing: 85,
  nodeRepulsion: 45000,
  idealEdgeLength: 130,
  edgeElasticity: 110,
  gravity: 0.9,
  nodeOverlap: 36,
  numIter: 1500
};
const cy = cytoscape({
  container: document.getElementById('cy'),
  elements: elements,
  style: [
    { selector: 'node', style: {
        'background-color': 'data(color)',
        'label': 'data(label)',
        'color': '#d9e0ec',
        'font-family': 'MemoryMeshHelvetica, Helvetica, Arial, sans-serif',
        'font-size': 11.5,
        'font-weight': 400,
        'text-valign': 'bottom',
        'text-margin-y': 7,
        'text-wrap': 'wrap',
        'text-max-width': 130,
        'text-outline-color': '#07090e',
        'text-outline-width': 2.5,
        'width': 'mapData(fact_count, 1, 8, 16, 36)',
        'height': 'mapData(fact_count, 1, 8, 16, 36)',
        'border-width': 1.5,
        'border-color': 'rgba(255, 255, 255, 0.22)',
        'underlay-color': 'data(color)',
        'underlay-padding': 6,
        'underlay-opacity': 0.18,
        'underlay-shape': 'ellipse',
        'overlay-opacity': 0,
        'transition-property': 'opacity, border-width, border-color, underlay-opacity, underlay-padding',
        'transition-duration': '170ms'
    }},
    { selector: 'node[?contested]', style: {
        'border-width': 2.5,
        'border-color': '#f85149',
        'underlay-color': '#f85149',
        'underlay-opacity': 0.28
    }},
    { selector: 'node[?historical]', style: {
        'background-opacity': 0.45,
        'border-style': 'dashed',
        'border-color': '#64748b',
        'underlay-opacity': 0.06,
        'color': '#8b95a5'
    }},
    { selector: 'edge', style: {
        'width': 1.35,
        'line-style': 'solid',
        'line-color': 'data(color)',
        'opacity': 0.58,
        'target-arrow-color': 'data(color)',
        'target-arrow-shape': 'triangle',
        'arrow-scale': 0.72,
        'curve-style': 'bezier',
        'label': 'data(display_label)',
        'font-family': 'MemoryMeshHelvetica, Helvetica, Arial, sans-serif',
        'font-size': 9,
        'color': '#9da6b8',
        'text-opacity': 0,
        'text-rotation': 'autorotate',
        'text-background-color': '#0c0f17',
        'text-background-opacity': 0.86,
        'text-background-padding': 2,
        'text-background-shape': 'roundrectangle',
        'overlay-opacity': 0,
        'transition-property': 'opacity, width, text-opacity, line-color',
        'transition-duration': '170ms'
    }},
    { selector: 'edge.show-labels', style: { 'text-opacity': 0.82 }},
    { selector: 'edge[line_style = "dashed"]', style: { 'line-style': 'dashed', 'line-dash-pattern': [5, 4], 'width': 2.2, 'opacity': 0.92 }},
    { selector: 'edge[line_style = "dotted"]', style: { 'line-style': 'dotted', 'width': 1.25, 'opacity': 0.42 }},
    { selector: 'node.hovered', style: {
        'border-width': 2.5,
        'border-color': '#ff4da6',
        'underlay-opacity': 0.42,
        'underlay-padding': 10,
        'color': '#ffffff',
        'font-weight': 700
    }},
    { selector: 'node.neighbor', style: {
        'opacity': 1,
        'color': '#f4f6fb',
        'underlay-opacity': 0.28
    }},
    { selector: 'edge.neighbor-edge', style: {
        'opacity': 0.96,
        'width': 2.3,
        'text-opacity': 1,
        'color': '#ffb3da'
    }},
    { selector: '.dimmed', style: {
        'opacity': 0.14,
        'text-opacity': 0.12,
        'underlay-opacity': 0
    }},
    { selector: ':selected', style: {
        'border-width': 3,
        'border-color': '#ff4da6',
        'underlay-color': '#ff4da6',
        'underlay-opacity': 0.45,
        'underlay-padding': 10
    }}
  ],
  layout: layoutOpts,
  wheelSensitivity: 0.18
});

const info = document.getElementById('info');
const infoBody = document.getElementById('info-body');
const searchInput = document.getElementById('search');

function applySearchFilter() {
  const q = (searchInput.value || '').trim().toLowerCase();
  cy.elements().removeClass('hovered neighbor neighbor-edge dimmed');
  if (!q) return;
  const matched = cy.nodes().filter(function(n) {
    const d = n.data();
    return String(d.label || '').toLowerCase().includes(q) || String(d.type || '').toLowerCase().includes(q);
  });
  if (matched.length === 0) {
    cy.elements().addClass('dimmed');
    return;
  }
  const hood = matched.closedNeighborhood();
  cy.elements().not(hood).addClass('dimmed');
  matched.addClass('hovered');
  hood.edges().addClass('neighbor-edge');
}

cy.on('mouseover', 'node', function(evt) {
  const node = evt.target;
  cy.container().style.cursor = 'pointer';
  const hood = node.closedNeighborhood();
  cy.elements().removeClass('hovered neighbor neighbor-edge dimmed');
  cy.elements().not(hood).addClass('dimmed');
  hood.nodes().not(node).addClass('neighbor');
  hood.edges().addClass('neighbor-edge');
  node.addClass('hovered');
});
cy.on('mouseout', 'node', function() {
  cy.container().style.cursor = 'default';
  applySearchFilter();
});
cy.on('mouseover', 'edge', function(evt) {
  cy.container().style.cursor = 'pointer';
  evt.target.addClass('neighbor-edge');
});
cy.on('mouseout', 'edge', function(evt) {
  cy.container().style.cursor = 'default';
  if (!(searchInput.value || '').trim()) {
    evt.target.removeClass('neighbor-edge');
  }
});

document.getElementById('btn-fit').addEventListener('click', function() {
  cy.animate({ fit: { eles: cy.elements(), padding: 105 }, duration: 260, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' });
});
document.getElementById('btn-relax').addEventListener('click', function() {
  cy.layout(layoutOpts).run();
});
document.getElementById('btn-labels').addEventListener('click', function(evt) {
  showEdgeLabels = !showEdgeLabels;
  evt.currentTarget.classList.toggle('active', showEdgeLabels);
  if (showEdgeLabels) cy.edges().addClass('show-labels');
  else cy.edges().removeClass('show-labels');
});
searchInput.addEventListener('input', applySearchFilter);
document.getElementById('info-close').addEventListener('click', function() {
  info.classList.remove('open');
  cy.elements().unselect();
});

function esc(value) {
  return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, function(c) {
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
  });
}
function show(html) { infoBody.innerHTML = html; info.classList.add('open'); info.scrollTop = 0; }
function sources(items) {
  if (!items || !items.length) return '<span style="color:#798396">no source recorded</span>';
  return items.map(function(s) { return '<code>' + esc(s) + '</code>'; }).join(' ');
}
function evidenceRows(items) {
  if (!items || !items.length) return '<div style="color:#798396">none recorded</div>';
  return items.map(function(e) {
    const sdate = e.source_date ? (' · source date ' + esc(e.source_date)) : '';
    const cap = e.captured_at ? (' · captured ' + esc(String(e.captured_at).slice(0, 10))) : '';
    return '<div class="ev"><b>' + esc(e.source_uri) + '</b><br/>'
      + '<span style="color:#9da6b8">' + esc(e.source_kind) + ' · ' + esc(e.source_location || 'no location')
      + sdate + cap + ' · trust ' + esc(e.trust_level) + '</span>'
      + (e.excerpt ? '<br/><i>' + esc(e.excerpt) + '</i>' : '') + '</div>';
  }).join('');
}
function historyRows(items, showSubject) {
  if (!items || !items.length) return '<div style="color:#798396">no history recorded</div>';
  return items.map(function(h) {
    const headline = showSubject && h.subject_label
      ? (esc(h.subject_label) + ' ' + esc(h.predicate_label || '') + ' ' + esc(h.object_label))
      : esc(h.object_label);
    return '<div class="hist"><b>' + headline + '</b> · <span class="tag">' + esc(h.status) + '</span>'
      + '<br/><span style="color:#9da6b8">valid ' + esc(h.valid_from) + ' → ' + esc(h.valid_to || 'open')
      + ' · entered ' + esc((h.recorded_at || '').slice(0, 10)) + '</span></div>';
  }).join('');
}
cy.on('tap', 'node', function(evt) {
  const d = evt.target.data();
  const factsHtml = (d.facts || []).map(function(f) {
    return '<div class="hist"><b>' + esc(f.statement) + '</b><br/>'
      + '<span class="tag">' + esc(f.status) + '</span>'
      + '<span style="color:#9da6b8">conf ' + esc(Number(f.confidence || 0).toFixed(2))
      + ' · valid ' + esc(f.valid_from) + ' → ' + esc(f.valid_to || 'open') + '</span></div>';
  }).join('') || '<div style="color:#798396">no relationships in this view</div>';
  show('<b>' + esc(d.label) + '</b><br/>'
    + '<span class="tag" style="border-color:rgba(255,77,166,0.45);color:#ffb3da">' + esc(d.type) + '</span>'
    + '<span class="tag">' + esc(d.status) + '</span>'
    + (d.contested ? '<span class="tag" style="color:#f85149;border-color:#f85149">contested</span>' : '')
    + (d.historical ? '<span class="tag" style="color:#8b949e">historical</span>' : '') + '<br/>'
    + '<span class="lbl">valid span</span> ' + esc(d.valid_from || '—') + ' → ' + esc(d.valid_to || 'open') + '<br/>'
    + '<span class="lbl">claims in view</span> ' + esc(d.fact_count)
    + (d.confidence_avg !== null && d.confidence_avg !== undefined ? ' · <span class="lbl">avg conf</span> ' + esc(Number(d.confidence_avg).toFixed(2)) : '') + '<br/>'
    + ((d.conflict_ids && d.conflict_ids.length) ? '<span class="lbl">conflicts</span> ' + esc(d.conflict_ids.join(', ')) + '<br/>' : '')
    + '<span class="lbl">sources</span><br/>' + sources(d.sources)
    + '<div class="ev"><span class="lbl">claims in view</span>' + factsHtml + '</div>'
    + '<div class="ev"><span class="lbl">evidence</span>' + evidenceRows(d.evidence) + '</div>'
    + '<div class="ev"><span class="lbl">full entity history</span>' + historyRows(d.history, true) + '</div>');
});
cy.on('tap', 'edge', function(evt) {
  const d = evt.target.data();
  show('<b>' + esc(d.statement || d.label) + '</b><br/>'
    + '<span class="tag" style="border-color:rgba(255,77,166,0.45);color:#ffb3da">' + esc(d.status) + '</span>'
    + (d.contested ? '<span class="tag" style="color:#f85149;border-color:#f85149">contested</span>' : '')
    + (d.historical ? '<span class="tag" style="color:#8b949e">historical</span>' : '') + '<br/>'
    + '<span class="lbl">relationship</span> ' + esc(d.relation) + '<br/>'
    + '<span class="lbl">confidence / authority</span> ' + esc(Number(d.confidence || 0).toFixed(2)) + ' / ' + esc(Number(d.authority || 0).toFixed(2)) + '<br/>'
    + '<span class="lbl">valid time</span> ' + esc(d.valid_from) + ' → ' + esc(d.valid_to || 'open') + '<br/>'
    + '<span class="lbl">entered MemoryMesh</span> ' + esc((d.recorded_at || '').slice(0, 16).replace('T', ' ')) + ' UTC'
    + (d.superseded_at ? ' · <span class="lbl">superseded</span> ' + esc((d.superseded_at || '').slice(0, 10)) : '') + '<br/>'
    + '<span class="lbl">scope</span> ' + esc(d.scope || 'global') + '<br/>'
    + '<span class="lbl">conflict</span> ' + esc(d.conflict_id || 'none') + '<br/>'
    + '<span class="lbl">sources</span><br/>' + sources(d.sources)
    + '<div class="ev"><span class="lbl">evidence</span>' + evidenceRows(d.evidence) + '</div>'
    + '<div class="ev"><span class="lbl">version history</span>' + historyRows(d.history, false) + '</div>');
});
cy.on('tap', function(evt) { if (evt.target === cy) info.classList.remove('open'); });
</script>
</body>
</html>
"""
    return (
        template.replace("__HEIGHT__", str(height))
        .replace("__FONT_FACES__", font_faces)
        .replace("__CYTOSCAPE__", cytoscape_js)
        .replace("__ELEMENTS__", elements_json)
    )


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def list_projects() -> list[str]:
    conn = open_conn()
    try:
        rows = conn.execute("SELECT project_id FROM projects ORDER BY created_at").fetchall()
        items = [row["project_id"] for row in rows]
        if PROJECT not in items:
            items.insert(0, PROJECT)
        return items
    finally:
        conn.close()


with st.sidebar:
    st.markdown(
        html_block(
            """
            <div class="mm-brand">
              <div class="mm-mark" aria-hidden="true">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/>
                  <path d="M8.3 10.9L15.7 7.1M8.3 13.1L15.7 16.9"/>
                </svg>
              </div>
              <div><div class="mm-brand-title">MemoryMesh</div>
              <div class="mm-brand-sub">Temporal engineering memory</div></div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    available_projects = list_projects()
    default_proj = st.session_state.get("active_project", PROJECT)
    if default_proj not in available_projects:
        default_proj = available_projects[0]
    PROJECT = st.selectbox(
        "Active workspace project",
        available_projects,
        index=available_projects.index(default_proj),
        key="active_project",
    )
    counts = db_counts()
    st.markdown(
        f"<div style='margin:6px 0 12px 0'><span class='mm-chip'>"
        f"<span class='status-dot' style='background:var(--pink);margin-right:2px'></span>"
        f"{esc(PROJECT)}</span></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='sidebar-note'><b>Current belief</b> {counts['facts_current']} facts · "
        f"<b>History</b> {counts['facts_historical']} · <b>Conflicts</b> {counts['conflicts_open']}</div>",
        unsafe_allow_html=True,
    )
    st.divider()

    page = st.radio(
        "Navigate",
        [
            "Overview",
            "Ingest Knowledge",
            "Repository Intelligence",
            "Knowledge Graph",
            "Memory Timeline",
            "Ask Memory",
        ],
        label_visibility="collapsed",
        key="nav",
    )

    st.divider()
    st.caption("Demo controls")
    if st.button("Seed Atlas demo data", width="stretch"):
        summary = seed_atlas(DB_FILE, PROJECT, reset=False)
        st.session_state["seed_summary"] = summary
        st.rerun()
    confirm_reset = st.checkbox("I want a clean database", value=False)
    if st.button("Reset & reseed demo", width="stretch", disabled=not confirm_reset):
        reset_database(DB_FILE)
        init_db(DB_FILE, project=PROJECT)
        conn = open_conn()
        try:
            seed_demo(conn, PROJECT)
        finally:
            conn.close()
        st.session_state.clear()
        st.rerun()

    st.divider()
    conn = open_conn()
    try:
        chain_ok, bad_seq = verify_chain(conn)
    finally:
        conn.close()
    if chain_ok:
        st.markdown(
            f"<div class='sidebar-note'><span class='status-dot' style='background:#3fb950'></span>"
            f"<b>Event chain verified</b><br/>{counts['events']} events · watermark {counts['last_event_seq']}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.error(f"Event chain broken at seq {bad_seq}")
    st.markdown(
        f"<div class='sidebar-note' style='margin-top:14px'>Local-first · SQLite<br/>v{__version__} · no paid APIs</div>",
        unsafe_allow_html=True,
    )

if "seed_summary" in st.session_state:
    summary = st.session_state.pop("seed_summary")
    if not summary.get("written_counts") and summary.get("duplicates"):
        st.info(
            f"Atlas demo already seeded — {summary['duplicates']} duplicate(s) skipped; no new writes."
        )
    else:
        st.success(f"Atlas demo seeded: {summary['counts']}")

# Re-read counts after possible seeding.
counts = db_counts()


# ---------------------------------------------------------------------------
# Shared page pieces
# ---------------------------------------------------------------------------

EXTRACT_EXAMPLE = """2026-10-01: Production backend uses Python 3.10. Source: docs/adr/ADR-001-backend-runtime.md
2026-10-12: Production backend migrated to Python 3.12. Source: docs/adr/ADR-012-python-312-migration.md
2026-10-15: Legacy worker uses Python 3.10. Source: docs/legacy-worker.md
2026-10-18: A teammate claims production still uses Python 3.10. Source: slack://atlas-eng/runtime-claims
2026-10-20: Production cache uses Redis. Source: docs/adr/ADR-020-cache.md
2026-10-22: Production cache migrated to Valkey. Source: docs/adr/ADR-022-valkey-migration.md"""


def metric_row(items: list[tuple[str, object, str]]) -> None:
    cols = st.columns(len(items))
    for col, (label, value, sub) in zip(cols, items):
        col.markdown(metric(label, value, sub), unsafe_allow_html=True)


def render_table(rows: list[dict], columns: list[tuple[str, str]]) -> None:
    """Render a table with HTML so the app does not depend on pandas/pyarrow."""

    if not rows:
        st.caption("No rows to display.")
        return
    head = "".join(
        f"<th style='text-align:left;padding:9px 11px;border-bottom:1px solid rgba(255,255,255,0.08);"
        f"background:rgba(22,26,37,0.88);font-size:12px;text-transform:uppercase;letter-spacing:.06em;"
        f"color:#ffb3da;font-family:MemoryMeshHelvetica, Helvetica, Arial, sans-serif;font-weight:700'>"
        f"{esc(label)}</th>"
        for _key, label in columns
    )
    body = []
    for index, row in enumerate(rows):
        background = "rgba(17,20,29,0.72)" if index % 2 == 0 else "rgba(21,25,36,0.78)"
        cells = "".join(
            f"<td style='padding:8px 11px;border-bottom:1px solid rgba(255,255,255,0.05);font-size:12px;"
            f"color:#eceef4;vertical-align:top;font-family:MemoryMeshHelvetica, Helvetica, Arial, sans-serif'>{esc(row.get(key, ''))}</td>"
            for key, _label in columns
        )
        body.append(f"<tr style='background:{background}'>{cells}</tr>")
    st.markdown(
        "<div style='overflow-x:auto;border:1px solid rgba(255,255,255,0.08);border-radius:10px;"
        "background:rgba(17,20,29,0.74);backdrop-filter:blur(12px)'>"
        "<table style='width:100%;border-collapse:collapse;font-family:MemoryMeshHelvetica, Helvetica, Arial, sans-serif'>"
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>",
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str, chip: str | None = None) -> None:
    chip_html = f"<span class='mm-chip'>{esc(chip)}</span>" if chip else ""
    st.markdown(
        html_block(
            f"""
            <div class="hero">
              <div class="hero-inner">
                <div>
                  <h1>{esc(title)}</h1>
                  <p>{esc(subtitle)}</p>
                </div>
                <div>{chip_html}</div>
              </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def section(title: str, subtitle: str = "") -> None:
    st.markdown(f"<div class='section-title'>{esc(title)}</div>", unsafe_allow_html=True)
    if subtitle:
        st.markdown(f"<div class='section-sub'>{esc(subtitle)}</div>", unsafe_allow_html=True)


def compact_fact_row(fact: dict) -> str:
    contested = fact.get("status") == "contested"
    row_class = "belief-row contested" if contested else "belief-row"
    return html_block(
        f"""
        <div class="{row_class}">
          <span class="belief-pred">{esc(fact.get('predicate_label'))}</span>
          <span class="belief-obj">{esc(fact.get('object_label'))}</span>
          {status_badge(fact.get('status', 'asserted'))}
          <span class="scope">{esc(scope_text(fact.get('scope') or {}))}</span>
          <span style="font-size:12px;color:var(--muted)">
            valid {esc(fact.get('valid_from'))} → {esc(fact.get('valid_to') or 'open')}
          </span>
        </div>
        """
    )


def render_conflict_card(conn, conflict: dict) -> None:
    severity = conflict.get("severity", "medium")
    severity_color = SEVERITY_COLORS.get(severity, "#8b949e")
    suggestion = conflict.get("suggestion") or {}
    suggested_id = suggestion.get("winner_fact_id")
    suggested_member = next(
        (member for member in conflict["members"] if member["fact_id"] == suggested_id), None
    )
    scorer = {
        item.get("fact_id"): item for item in (suggestion.get("scores") or []) if item.get("fact_id")
    }
    st.markdown(
        html_block(
            f"""
            <div class="card" style="border-color:{severity_color}55;background:rgba(19,18,26,0.82)">
              <div class="fact-top">
                <span class="fact-subject">{esc(conflict.get('subject_label'))}</span>
                <span class="fact-pred">{esc(conflict.get('predicate_label'))}</span>
                {badge(severity + ' severity', severity_color)}
                {status_badge(conflict.get('status', 'open'))}
                <span class="scope">{esc(scope_text(conflict.get('scope') or {}))}</span>
                <span class="mono" style="font-size:12px;color:var(--dim)">{esc(conflict.get('conflict_id'))}</span>
              </div>
              <div class="fact-meta">
                Opened {esc(fmt_ts(conflict.get('opened_at')))} · {len(conflict.get('members', []))} competing claims ·
                every claim is preserved in the append-only ledger until a human decides.
              </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    for member in conflict["members"]:
        is_suggested = member["fact_id"] == suggested_id
        is_winner = conflict.get("winner_fact_id") == member["fact_id"]
        classes = "conflict-side win" if (is_winner or (conflict.get("status") == "open" and is_suggested)) else "conflict-side"
        score = member.get("arbitration_score")
        if score is None and member["fact_id"] in scorer:
            score = scorer[member["fact_id"]].get("score")
        score_text = f"score {float(score):.3f}" if isinstance(score, (int, float)) else "score —"
        sources = ", ".join(f"<code>{esc(s)}</code>" for s in member.get("sources", [])) or "—"
        ev_items = member.get("evidence") or []
        trust_tags = ", ".join(sorted({ev.get("trust_level", "untrusted") for ev in ev_items})) or "untrusted"
        excerpt_html = ""
        if ev_items and ev_items[0].get("excerpt"):
            excerpt_html = (
                f"<div style='font-size:12px;color:var(--muted);margin-top:4px;font-style:italic'>"
                f"“{esc(ev_items[0]['excerpt'])}”</div>"
            )
        components = member.get("arbitration_components") or (
            scorer.get(member["fact_id"], {}).get("components")
        )
        weights = member.get("arbitration_weights") or (
            scorer.get(member["fact_id"], {}).get("weights")
        )
        component_html = ""
        if components:
            cells = []
            for name in ("authority", "recency", "confidence", "corroboration", "specificity"):
                if name not in components:
                    continue
                weight = (weights or {}).get(name)
                weight_text = f" · w {float(weight):.2f}" if isinstance(weight, (int, float)) else ""
                cells.append(
                    f"<span class='scope'>{esc(name)} {float(components[name]):.2f}{esc(weight_text)}</span>"
                )
            component_html = (
                "<div class='fact-meta' style='margin-top:7px'>"
                "<span style='color:var(--dim);font-size:12px;text-transform:uppercase;letter-spacing:.08em'>"
                "Arbitration components</span><br/>" + " ".join(cells) + "</div>"
            )
        winner_badge = badge("winner", "#3fb950") if is_winner else (
            badge("suggested", "#3fb950") if (conflict.get("status") == "open" and is_suggested) else ""
        )
        st.markdown(
            html_block(
                f"""
                <div class="{classes}">
                  <div class="fact-top">
                    <span class="fact-obj">{esc(member.get('object_label'))}</span>
                    {status_badge(member.get('status'))}
                    <span class="scope">{esc(score_text)}</span>
                    <span class="scope">confidence {float(member.get('confidence') or 0):.2f}</span>
                    <span class="scope">authority {float(member.get('authority') or 0):.2f}</span>
                    <span class="scope">trust {esc(trust_tags)}</span>
                    {winner_badge}
                  </div>
                  <div class="fact-meta" style="color:var(--ink-soft);margin-top:5px">{esc(member.get('statement'))}</div>
                  <div class="fact-src">Sources: {sources}</div>
                  {excerpt_html}
                  <div class="fact-meta mono">
                    {esc(member.get('fact_id'))} · valid {esc(member.get('valid_from'))} → {esc(member.get('valid_to') or 'open')} ·
                    entered {esc(fmt_ts(member.get('recorded_at')))}
                  </div>
                  {component_html}
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    timeline_entries = conflict.get("timeline") or []
    if timeline_entries:
        entries = []
        for item in timeline_entries:
            sources = ", ".join(item.get("sources") or []) or "—"
            entries.append(
                f"<div class='conflict-tl-item'><b style='color:var(--ink)'>{esc(item.get('object_label'))}</b>"
                f" · {esc(item.get('status'))} · conf {float(item.get('confidence') or 0):.2f}<br/>"
                f"valid {esc(item.get('valid_from'))} → {esc(item.get('valid_to') or 'open')} · "
                f"entered {esc(fmt_ts(item.get('recorded_at')))}<br/>"
                f"<span style='color:var(--dim)'>{esc(sources)}</span></div>"
            )
        st.markdown(
            "<div class='fact-meta' style='margin:10px 0 4px 0;color:var(--muted);"
            "font-weight:700;text-transform:uppercase;font-size:12px;letter-spacing:.08em'>"
            "Competing claims timeline</div>"
            f"<div class='conflict-tl'>{''.join(entries)}</div>",
            unsafe_allow_html=True,
        )

    if suggestion:
        reason = suggestion.get("reason") or ""
        winner_text = suggested_member.get("object_label") if suggested_member else "no automatic winner"
        margin = suggestion.get("margin")
        margin_text = f" · margin {float(margin):.3f}" if isinstance(margin, (int, float)) else ""
        mode = suggestion.get("mode") or "manual"
        box_class = "rec-box warn" if not suggested_member else "rec-box"
        st.markdown(
            html_block(
                f"""
                <div class="{box_class}">
                  <div style="font-size:13px;font-weight:700;color:var(--ink)">
                    Arbitration recommendation · {esc(winner_text)}
                  </div>
                  <div style="font-size:13px;color:var(--muted);margin-top:4px;line-height:1.55;max-width:68ch">
                    {esc(reason)} Mode: {esc(mode)}{esc(margin_text)}. Genuine conflicts are never
                    auto-resolved by confidence score alone.
                  </div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    deferred = conflict.get("deferred") or {}
    if deferred.get("count"):
        st.caption(
            f"Deferred {int(deferred['count'])} time(s). Last deferral "
            f"{fmt_ts(deferred.get('last_deferred_at'))}: {deferred.get('last_rationale')}"
        )

    decision_history = conflict.get("decision_history") or []
    if decision_history:
        with st.expander(
            f"Decision & audit history ({len(decision_history)} event(s))", expanded=False
        ):
            hist_rows = []
            for ev in decision_history:
                payload = ev.get("payload") or {}
                detail = payload.get("rationale") or payload.get("reason") or (
                    f"winner={payload['winner']}" if payload.get("winner") else ""
                ) or json.dumps(payload, ensure_ascii=False)
                hist_rows.append(
                    {
                        "seq": ev["seq"],
                        "event": ev["event_type"],
                        "actor": ev.get("actor") or "system",
                        "recorded_at": fmt_ts(ev.get("recorded_at")),
                        "detail": detail,
                        "hash": (ev.get("hash") or "")[:12],
                    }
                )
            render_table(
                hist_rows,
                [
                    ("seq", "#"),
                    ("event", "Decision event"),
                    ("actor", "Actor"),
                    ("recorded_at", "Recorded"),
                    ("detail", "Details / Rationale"),
                    ("hash", "Hash"),
                ],
            )

    if conflict.get("status") != "open":
        st.caption(
            f"Resolved {fmt_ts(conflict.get('resolved_at'))} via {conflict.get('resolution_method')}: "
            f"{conflict.get('resolution_rationale') or 'no rationale recorded'}"
        )
        return
    labels = [
        f"{member.get('object_label')} · {member.get('fact_id', '')[-8:]} ({member.get('status')})"
        for member in conflict["members"]
    ]
    default_index = next(
        (i for i, member in enumerate(conflict["members"]) if member["fact_id"] == suggested_id), 0
    )
    winner_choice = st.radio(
        "Claim to keep",
        labels,
        index=default_index,
        key=f"winner_{conflict['conflict_id']}",
        horizontal=False,
    )
    rationale = st.text_input(
        "Resolution rationale",
        key=f"rationale_{conflict['conflict_id']}",
        placeholder="e.g. ADR-012 is the reviewed migration record.",
    )
    resolve_col, defer_col = st.columns([1, 1])
    if resolve_col.button(
        "Resolve conflict", key=f"resolve_{conflict['conflict_id']}", type="primary"
    ):
        winner_id = conflict["members"][labels.index(winner_choice)]["fact_id"]
        resolve_conflict(
            conn,
            conflict["conflict_id"],
            winner_id,
            method="human",
            rationale=rationale or "Human review in the MemoryMesh UI.",
        )
        st.session_state["flash"] = "Conflict resolved. The losing claim is retained as historical."
        st.rerun()
    if defer_col.button("Keep unresolved", key=f"defer_{conflict['conflict_id']}"):
        keep_conflict_unresolved(
            conn,
            conflict["conflict_id"],
            rationale=rationale or "Kept open for further human review.",
        )
        st.session_state["flash"] = (
            "Conflict kept unresolved. The deferral is recorded in the append-only ledger."
        )
        st.rerun()


# ---------------------------------------------------------------------------
# 1. Overview
# ---------------------------------------------------------------------------


def render_overview() -> None:
    conn = open_conn()
    try:
        flash = st.session_state.pop("flash", None)
        if flash:
            st.success(flash)
        s = memory_stats(conn, PROJECT)
        active = current_facts(conn, PROJECT, include_contested=True)
        open_conflicts = list_conflicts(conn, PROJECT, status="open")
        history_conflicts = [
            item for item in list_conflicts(conn, PROJECT, status=None) if item["status"] != "open"
        ]
        chain_ok, bad_seq = verify_chain(conn)

        page_header(
            "Overview",
            "What Atlas currently believes, what changed, and where sources disagree. "
            "Every statement below is backed by recorded evidence — not by a model's guess.",
            "bitemporal · hash-chained",
        )
        metric_row(
            [
                ("Current facts", s["facts_current"], "active beliefs"),
                ("Historical facts", s["facts_historical"], "preserved, never deleted"),
                ("Open conflicts", s["conflicts_open"], "need human review"),
                ("Contested claims", s["facts_contested"], "visible, not auto-resolved"),
            ]
        )
        st.write("")
        metric_row(
            [
                ("Entities", s["entities"], "services & technologies"),
                ("Evidence", s["evidence"], "sources attached"),
                ("Events", s["events"], "hash-chained ledger"),
                ("Ingestions", s["ingestions"], "including rejects"),
            ]
        )

        section("Current belief", "Active facts. Contested values stay visible until reviewed.")
        grouped: dict[str, list[dict]] = {}
        for fact in active:
            grouped.setdefault(fact["subject_label"], []).append(fact)
        if not grouped:
            st.markdown(
                "<div class='empty'>No facts yet. Seed the Atlas demo from the sidebar, "
                "or add a claim in <b>Ingest Knowledge</b>.</div>",
                unsafe_allow_html=True,
            )
        for subject, facts in sorted(grouped.items()):
            rows = "".join(compact_fact_row(fact) for fact in facts)
            warning = ""
            if any(fact["status"] == "contested" for fact in facts):
                warning = (
                    "<div style='display:flex;align-items:center;gap:6px;font-size:12px;color:var(--red);margin-top:8px;font-weight:600'>"
                    "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
                    "<path d='M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z'/><line x1='12' y1='9' x2='12' y2='13'/><line x1='12' y1='17' x2='12.01' y2='17'/></svg>"
                    "<span>Competing sources disagree about this subject. Both claims are preserved.</span></div>"
                )
            st.markdown(
                html_block(
                    f"<div class='card'><div class='belief-subject'>{esc(subject)}</div>"
                    f"{rows}{warning}</div>"
                ),
                unsafe_allow_html=True,
            )

        if active:
            fact_lookup = {
                fact["fact_id"]: f"{fact['subject_label']} · {fact['predicate_label']} → "
                f"{fact['object_label']} [{fact['status']}]"
                for fact in active
            }
            selected_ov = st.selectbox(
                "Trace provenance for an active belief",
                list(fact_lookup.keys()),
                format_func=lambda fid: fact_lookup.get(fid, fid),
                key="overview_fact_trace",
            )
            if selected_ov:
                provenance_expander(
                    conn, selected_ov, fact_lookup.get(selected_ov, selected_ov), key_prefix="ov_prov"
                )

        if s["facts_historical"]:
            st.caption(
                f"{s['facts_historical']} historical fact(s) are preserved. Open "
                "**Memory Timeline** to inspect them."
            )

        section(
            "Conflict intelligence",
            "Deterministic arbitration surfaces recommendations and scores, while genuine "
            "conflicts remain open for human confirmation. Decision history is append-only.",
        )
        tab_open, tab_resolved = st.tabs(
            [
                f"Open conflicts ({len(open_conflicts)})",
                f"Decision history & resolved ({len(history_conflicts)})",
            ]
        )
        with tab_open:
            if not open_conflicts:
                st.markdown(
                    "<div class='empty'>No open conflicts. Ingest a competing claim in the same "
                    "context to create one.</div>",
                    unsafe_allow_html=True,
                )
            for conflict in open_conflicts:
                render_conflict_card(conn, conflict)
        with tab_resolved:
            if not history_conflicts:
                st.markdown(
                    "<div class='empty'>No resolved or dismissed conflicts yet. Once you resolve "
                    "a conflict, its winner, retracted loser, rationale, and audit events stay here.</div>",
                    unsafe_allow_html=True,
                )
            for conflict in history_conflicts:
                render_conflict_card(conn, conflict)

        section("Recent activity", "The latest ingestion decisions recorded by the store.")
        ingestions = recent_ingestions(conn, PROJECT, limit=6)
        if not ingestions:
            st.markdown("<div class='empty'>No ingestion activity yet.</div>", unsafe_allow_html=True)
        for item in ingestions:
            st.markdown(
                html_block(
                    f"""
                    <div class="card" style="padding:11px 14px;margin-bottom:7px">
                      <div class="fact-top">
                        {outcome_badge(item.get('outcome'))}
                        <span class="fact-subject">{esc(item.get('subject_label'))}</span>
                        <span class="fact-pred">{esc((item.get('predicate') or '').replace('_', ' '))}</span>
                        <span class="fact-obj">{esc(item.get('object_text'))}</span>
                        <span style="font-size:12px;color:var(--dim);margin-left:auto">{esc(fmt_ts(item.get('recorded_at')))}</span>
                      </div>
                      <div class="fact-meta">{esc(item.get('reason'))}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

        st.divider()
        if chain_ok:
            st.caption(
                f"Ledger verified: {s['events']} events, watermark {s['last_event_seq']}. "
                "Every write is appended to a hash chain."
            )
        else:
            st.error(f"Event chain broken at sequence {bad_seq}.")
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 2. Ingest knowledge
# ---------------------------------------------------------------------------


def render_ingest() -> None:
    conn = open_conn()
    try:
        page_header(
            "Ingest Knowledge",
            "Record a structured claim, extract claims from text, or import a Graphify "
            "graph.json. The store decides ADD, SUPERSEDE, COEXIST, CONFLICT, REJECT or DUPLICATE.",
            "writes are event-logged",
        )

        last = st.session_state.get("last_ingest_result")
        if last:
            st.markdown("<div class='section-title'>Last decision</div>", unsafe_allow_html=True)
            render_outcome(last)
            if st.button("Clear last decision", key="clear_last_ingest"):
                st.session_state.pop("last_ingest_result", None)
                st.rerun()

        predicates = sorted(all_predicates().keys())
        subject_types = ["service", "technology", "team", "concept", "code", "document", "decision"]
        object_types = ["technology", "service", "team", "concept", "code", "document", "decision"]
        source_kinds = [
            "doc",
            "code",
            "commit",
            "pull_request",
            "issue",
            "conversation",
            "human",
            "inference",
            "import",
            "other",
        ]

        tab_structured, tab_text, tab_graphify, tab_recent = st.tabs(
            ["Structured claim", "Extract from text", "Import Graphify", "Recent ingestions"]
        )

        with tab_structured:
            section(
                "Record one claim",
                "Confidence and authority are explicit inputs, not invented scores.",
            )
            with st.form("structured_ingest"):
                col1, col2, col3 = st.columns([1.15, 1, 1])
                subject = col1.text_input("Subject", value="backend")
                subject_type = col2.selectbox("Subject type", subject_types)
                predicate = col3.selectbox("Predicate", predicates, index=predicates.index("uses_runtime") if "uses_runtime" in predicates else 0)
                col4, col5, col6 = st.columns([1.15, 1, 1])
                obj = col4.text_input("Object", value="Python 3.13")
                object_type = col5.selectbox("Object type", object_types)
                object_kind = col6.selectbox("Object kind", ["entity", "literal"])
                col7, col8, col9 = st.columns(3)
                env_choice = col7.selectbox(
                    "Environment", ["production", "staging", "development", "test", "global"]
                )
                valid_from = col8.date_input("Valid from", value=date(2026, 10, 24))
                change = col9.selectbox("Change mode", ["auto", "assert", "supersede"])
                col10, col11 = st.columns(2)
                confidence = col10.slider("Confidence", 0.0, 1.0, 0.85, 0.05)
                authority = col11.slider("Source authority", 0.0, 1.0, 0.70, 0.05)
                statement = st.text_input(
                    "Statement (optional)",
                    placeholder="Leave blank to generate one from subject, predicate and object.",
                )
                st.markdown("**Evidence**")
                col12, col13 = st.columns([1, 1])
                source_uri = col12.text_input("Source URI", value="manual://ingest-form")
                source_kind = col13.selectbox("Source kind", source_kinds, index=0)
                col14, col15, col16 = st.columns([1, 1, 2])
                source_location = col14.text_input("Location", value="manual entry")
                trust_level = col15.selectbox("Trust", ["reviewed", "untrusted", "trusted"], index=0)
                excerpt = col16.text_input("Excerpt", value="Claim entered in the MemoryMesh demo UI.")
                sdate_col1, sdate_col2 = st.columns([1, 1])
                include_source_date = sdate_col1.checkbox(
                    "Include explicit source date",
                    value=False,
                    help="Only set when the source document specifies an original date.",
                )
                source_date_val = sdate_col2.date_input("Source date", value=date(2026, 10, 24))
                with_evidence = st.checkbox(
                    "Attach this source evidence",
                    value=True,
                    help="Uncheck to demonstrate REJECT: unsupported claims are refused.",
                )
                submitted = st.form_submit_button("Record claim", type="primary")

            if submitted:
                scope = {} if env_choice == "global" else {"env": env_choice}
                evidence = (
                    [
                        EvidenceIn(
                            source_kind=source_kind,
                            source_uri=source_uri,
                            source_location=source_location or None,
                            source_date=source_date_val.isoformat() if include_source_date else None,
                            excerpt=excerpt or None,
                            trust_level=trust_level,
                        )
                    ]
                    if with_evidence
                    else []
                )
                try:
                    candidate = CandidateFact(
                        subject=subject,
                        subject_type=subject_type,
                        predicate=predicate,
                        object=obj,
                        object_kind=object_kind,
                        object_type=object_type,
                        scope=scope,
                        valid_from=valid_from.isoformat(),
                        confidence=confidence,
                        authority=authority,
                        change=change,
                        statement=statement or None,
                        evidence=evidence,
                    )
                except ValidationError as exc:
                    st.error(f"Invalid claim: {exc}")
                else:
                    result = record_fact(conn, PROJECT, candidate)
                    st.session_state["last_ingest_result"] = result.model_dump(mode="json")
                    st.rerun()

        with tab_text:
            section(
                "Extract claims from text",
                "Deterministic rules run locally. Gemini is optional and only used when configured.",
            )
            if st.button("Load Atlas example text", key="load_extract_example"):
                st.session_state["extract_text"] = EXTRACT_EXAMPLE
                st.session_state.pop("extracted", None)
                st.session_state.pop("extract_results", None)
                st.rerun()
            text = st.text_area(
                "Text",
                key="extract_text",
                height=190,
                placeholder="Paste release notes, ADR excerpts or a chat thread...",
            )
            col1, col2, col3 = st.columns(3)
            extract_default_date = col1.date_input("Default date", value=date(2026, 10, 24), key="extract_date")
            extract_source = col2.text_input("Default source URI", value="manual://text-entry")
            extract_env = col3.selectbox(
                "Default environment", ["production", "staging", "development", "test"], key="extract_env"
            )
            engine_options = ["Rule-based (local)"]
            if gemini_available():
                engine_options.append("Gemini (optional)")
            engine = st.radio("Extractor", engine_options, horizontal=True, key="extract_engine_choice")
            if st.button("Extract claims", type="primary", key="extract_button"):
                if not text.strip():
                    st.warning("Paste some text first.")
                else:
                    try:
                        if engine == "Gemini (optional)":
                            candidates = extract_with_gemini(
                                text,
                                default_date=extract_default_date.isoformat(),
                                default_source_uri=extract_source,
                                actor="human:gemini",
                            )
                        else:
                            candidates = extract_rule_based(
                                text,
                                default_date=extract_default_date.isoformat(),
                                default_source_uri=extract_source,
                                actor="human:text-entry",
                                default_env=extract_env,
                            )
                    except Exception as exc:  # Gemini failures must fall back to rules.
                        st.warning(f"Gemini extraction failed ({exc}). Falling back to rule-based extraction.")
                        candidates = extract_rule_based(
                            text,
                            default_date=extract_default_date.isoformat(),
                            default_source_uri=extract_source,
                            actor="human:text-entry",
                            default_env=extract_env,
                        )
                    st.session_state["extracted"] = [
                        candidate.model_dump(mode="json") for candidate in candidates
                    ]
                    st.session_state.pop("extract_results", None)
                    st.rerun()

            extracted = st.session_state.get("extracted")
            if extracted:
                st.markdown(
                    f"<div class='section-title'>Extracted {len(extracted)} claim(s)</div>",
                    unsafe_allow_html=True,
                )
                for item in extracted:
                    candidate = CandidateFact.model_validate(item)
                    st.markdown(
                        html_block(
                            f"""
                            <div class="fact-card">
                              <div class="fact-top">
                                <span class="fact-subject">{esc(candidate.subject)}</span>
                                <span class="fact-pred">{esc(candidate.predicate.replace('_', ' '))}</span>
                                <span class="fact-obj">{esc(candidate.object)}</span>
                                <span class="scope">{esc(scope_text(candidate.scope))}</span>
                              </div>
                              <div class="fact-meta">
                                valid from {esc(candidate.valid_from)} · confidence {candidate.confidence:.2f} ·
                                authority {candidate.authority:.2f} · change <b>{esc(candidate.change)}</b> ·
                                source <code>{esc(candidate.evidence[0].source_uri if candidate.evidence else 'none')}</code>
                              </div>
                              <div class="fact-src">{esc(candidate.statement or candidate.display_statement())}</div>
                            </div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
                col_a, col_b = st.columns([1, 3])
                if col_a.button("Record all claims", type="primary", key="record_extracted"):
                    results = []
                    for item in extracted:
                        candidate = CandidateFact.model_validate(item)
                        results.append(record_fact(conn, PROJECT, candidate).model_dump(mode="json"))
                    st.session_state["extract_results"] = results
                    st.session_state.pop("extracted", None)
                    st.rerun()
                if col_b.button("Discard preview", key="discard_extracted"):
                    st.session_state.pop("extracted", None)
                    st.rerun()

            results = st.session_state.get("extract_results")
            if results:
                st.markdown("<div class='section-title'>Recorded outcomes</div>", unsafe_allow_html=True)
                for result in results:
                    render_outcome(result)
                if st.button("Clear outcomes", key="clear_extract_results"):
                    st.session_state.pop("extract_results", None)
                    st.rerun()

        with tab_graphify:
            section(
                "Import a Graphify graph",
                "Code relations are imported as multi-valued facts, so they cannot create false "
                "value conflicts.",
            )
            uploaded = st.file_uploader("Upload graph.json", type=["json"])
            col1, col2 = st.columns(2)
            graphify_date = col1.date_input("Default valid-from", value=date(2026, 10, 25), key="graphify_date")
            graphify_actor = col2.text_input("Actor", value="import:graphify", key="graphify_actor")
            st.caption(
                "With no upload, the bundled sample `demo/graphify_sample.json` is imported into Atlas."
            )
            if st.button("Import Graphify graph", type="primary", key="import_graphify"):
                try:
                    if uploaded is not None:
                        data = json.loads(uploaded.getvalue().decode("utf-8"))
                        source_name = uploaded.name
                    else:
                        data = str(ROOT / "demo" / "graphify_sample.json")
                        source_name = "demo/graphify_sample.json"
                    summary = import_graphify(
                        conn,
                        data,
                        project_id=PROJECT,
                        default_date=graphify_date.isoformat(),
                        actor=graphify_actor or "import:graphify",
                    )
                    summary["source_name"] = source_name
                    st.session_state["graphify_summary"] = summary
                    st.rerun()
                except Exception as exc:
                    st.error(f"Import failed: {exc}")

            summary = st.session_state.get("graphify_summary")
            if summary:
                st.markdown(
                    f"<div class='section-title'>Imported {summary.get('imported', 0)} link(s)</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    " ".join(outcome_badge(name) + f" {count}" for name, count in summary.get("counts", {}).items()),
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Source: {summary.get('source_name')} · {summary.get('nodes', 0)} nodes · "
                    f"{summary.get('links', 0)} links in the file."
                )
                for item in summary.get("results", []):
                    st.markdown(
                        html_block(
                            f"""
                            <div class="card" style="padding:10px 13px;margin-bottom:6px">
                              <div class="fact-top">{outcome_badge(item.get('outcome'))}
                                <span style="font-size:13px">{esc(item.get('statement'))}</span></div>
                              <div class="fact-meta">{esc(item.get('reason'))}</div>
                            </div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
                if st.button("Clear import summary", key="clear_graphify"):
                    st.session_state.pop("graphify_summary", None)
                    st.rerun()

        with tab_recent:
            section("Recent ingestion attempts", "Rejected claims are logged too, with their reason.")
            ingestions = recent_ingestions(conn, PROJECT, limit=50)
            if not ingestions:
                st.markdown("<div class='empty'>No ingestion activity yet.</div>", unsafe_allow_html=True)
            for item in ingestions:
                st.markdown(
                    html_block(
                        f"""
                        <div class="card" style="padding:10px 14px;margin-bottom:6px">
                          <div class="fact-top">
                            {outcome_badge(item.get('outcome'))}
                            <span class="fact-subject">{esc(item.get('subject_label'))}</span>
                            <span class="fact-pred">{esc((item.get('predicate') or '').replace('_', ' '))}</span>
                            <span class="fact-obj">{esc(item.get('object_text'))}</span>
                            <span style="font-size:12px;color:var(--dim);margin-left:auto">{esc(fmt_ts(item.get('recorded_at')))}</span>
                          </div>
                          <div class="fact-meta">{esc(item.get('reason'))}</div>
                          <div class="fact-meta mono" style="font-size:12px;color:var(--dim)">
                            {esc(item.get('scope_key') or 'global')} · {esc(item.get('fact_id') or 'no fact')}
                          </div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Knowledge graph
# ---------------------------------------------------------------------------


def render_graph() -> None:
    conn = open_conn()
    try:
        page_header(
            "Knowledge Graph",
            "A live projection of current and historical facts. Filter by temporal status, "
            "then open any node or edge to trace its claim back to the original source.",
            "Cytoscape.js · offline",
        )
        col1, col2, col3, col4 = st.columns([1.15, 1.15, 1, 1])
        mode = col1.selectbox(
            "Time context", ["Current belief", "As of (valid time)", "As known (transaction time)"]
        )
        as_of = None
        as_known = None
        if mode == "As of (valid time)":
            as_of = col2.date_input("As of", value=date(2026, 10, 5), key="graph_as_of").isoformat()
        elif mode == "As known (transaction time)":
            as_known = col2.date_input(
                "As known on", value=date(2026, 10, 18), key="graph_as_known"
            ).isoformat()
        else:
            col2.caption("Current belief uses every non-historical status.")
        filter_keys = list(GRAPH_FILTER_LABELS.keys())
        status_filter = col3.selectbox(
            "Status filter",
            filter_keys,
            index=0,
            format_func=lambda key: GRAPH_FILTER_LABELS[key],
            key="graph_status_filter",
            help="Historical and superseded relationships remain queryable; nothing is deleted.",
        )
        env_choice = col4.selectbox(
            "Environment", ["All", "production", "staging", "development", "test"], key="graph_env"
        )
        include_contested = st.checkbox(
            "Include contested claims", value=True, key="graph_contested",
            help="Contested claims stay in the graph so disagreements are never hidden.",
        )
        env_filter = None if env_choice == "All" else env_choice

        sub_res = project_subgraph(
            conn,
            PROJECT,
            max_nodes=180,
            max_edges=320,
            as_of=as_of,
            as_known=as_known,
            include_contested=include_contested,
            env=env_filter,
            status_filter=status_filter,
        )
        graph = sub_res["graph"]
        graph_info = graph_stats(graph)
        if sub_res["truncated"]:
            st.info(
                f"Large graph truncated for browser responsiveness: showing top "
                f"{graph_info['nodes']} of {sub_res['total_nodes']} nodes and "
                f"{graph_info['edges']} of {sub_res['total_edges']} edges. "
                "Use Repository Intelligence -> Codebase Explorer to focus on a specific module or symbol."
            )
        metric_row(
            [
                ("Nodes", graph_info["nodes"], "entities in view"),
                ("Edges", graph_info["edges"], "fact versions"),
                ("Contested", graph_info["contested"], "disputed relations"),
                ("Historical", graph_info["historical"], "superseded / retracted"),
                ("Components", graph_info["components"], "weakly connected"),
            ]
        )
        st.write("")
        if status_filter == "contested" and not include_contested:
            st.info(
                "Include contested claims is unchecked, so contested relationships are hidden."
            )
        if graph.number_of_nodes() == 0:
            st.markdown(
                "<div class='empty'>No facts match this time, status and scope. Try another "
                "checkpoint, choose <b>All knowledge</b>, or seed the Atlas demo.</div>",
                unsafe_allow_html=True,
            )
        else:
            rendered_html = graph_html(graph, height=640)
            if hasattr(st, "iframe"):
                st.iframe(rendered_html, height=680)
            else:
                components.html(rendered_html, height=680, scrolling=False)
            st.caption(
                "Click a node or edge in the graph for an inline popup showing claims, dates, "
                "evidence, conflict status, and history. Use the inspector below for full provenance."
            )

            section(
                "Inspect provenance & history",
                "Inspect any relationship (edge) or entity (node) in this graph view.",
            )
            tab_edge_prov, tab_node_prov = st.tabs(
                ["Inspect relationship (edge)", "Inspect entity (node)"]
            )
            with tab_edge_prov:
                edge_options: list[tuple[str, str]] = []
                for source, target, _key, attrs in graph.edges(keys=True, data=True):
                    from_label = graph.nodes[source].get("label", source)
                    to_label = graph.nodes[target].get("label", target)
                    relation = attrs.get("relation_label") or attrs.get("relation")
                    status = attrs.get("status")
                    edge_options.append(
                        (
                            attrs.get("fact_id", str(_key)),
                            f"{from_label} — {relation} → {to_label} [{status}]",
                        )
                    )
                edge_options.sort(key=lambda item: item[1].lower())
                fact_ids = [item[0] for item in edge_options]
                lookup = dict(edge_options)
                default_fact = next(
                    (fid for fid in fact_ids if "3.12" in lookup[fid]), fact_ids[0]
                ) if fact_ids else None
                selected_edge = st.selectbox(
                    "Relationship",
                    fact_ids,
                    index=fact_ids.index(default_fact) if default_fact else 0,
                    format_func=lambda fid: lookup.get(fid, fid),
                    key="graph_edge_select",
                )
                if selected_edge:
                    provenance_expander(
                        conn, selected_edge, lookup.get(selected_edge, selected_edge), key_prefix="graph_edge_prov"
                    )

            with tab_node_prov:
                node_options = sorted(
                    [
                        (node_id, f"{attrs.get('label', node_id)} ({attrs.get('entity_type', 'concept')})")
                        for node_id, attrs in graph.nodes(data=True)
                    ],
                    key=lambda item: item[1].lower(),
                )
                node_ids = [item[0] for item in node_options]
                node_lookup = dict(node_options)
                selected_node = st.selectbox(
                    "Entity node",
                    node_ids,
                    format_func=lambda nid: node_lookup.get(nid, nid),
                    key="graph_node_select",
                )
                if selected_node:
                    with st.expander(
                        f"Entity provenance & history · {node_lookup.get(selected_node, selected_node)}",
                        expanded=True,
                    ):
                        render_entity_provenance(conn, PROJECT, selected_node)

            with st.expander("Inspect edge data", expanded=False):
                edge_rows = []
                for source, target, _key, attrs in graph.edges(keys=True, data=True):
                    edge_rows.append(
                        {
                            "from": graph.nodes[source].get("label", source),
                            "relation": attrs.get("relation_label") or attrs.get("relation"),
                            "to": graph.nodes[target].get("label", target),
                            "status": attrs.get("status"),
                            "confidence": round(float(attrs.get("confidence_score") or 0), 2),
                            "valid_from": attrs.get("valid_from"),
                            "valid_to": attrs.get("valid_to") or "open",
                            "recorded_at": fmt_ts(attrs.get("recorded_at")),
                            "evidence": int(attrs.get("evidence_count") or 0),
                            "sources": ", ".join(attrs.get("sources") or []),
                        }
                    )
                render_table(
                    edge_rows,
                    [
                        ("from", "From"),
                        ("relation", "Relation"),
                        ("to", "To"),
                        ("status", "Status"),
                        ("confidence", "Conf."),
                        ("valid_from", "Valid from"),
                        ("valid_to", "Valid to"),
                        ("recorded_at", "Entered MemoryMesh"),
                        ("evidence", "Evidence"),
                        ("sources", "Sources"),
                    ],
                )

        export_graph = project(
            conn,
            PROJECT,
            as_of=as_of,
            as_known=as_known,
            include_contested=include_contested,
            env=env_filter,
        )
        export_meta = {
            "schema_version": 1,
            "project_id": PROJECT,
            "as_of": as_of,
            "as_known": as_known,
            "event_watermark": last_seq(conn),
            "node_count": export_graph.number_of_nodes(),
            "edge_count": export_graph.number_of_edges(),
        }
        payload = graphify_payload(export_graph, export_meta)
        st.download_button(
            "Download Graphify-compatible graph.json",
            data=json.dumps(payload, indent=2, ensure_ascii=False),
            file_name="graph.json",
            mime="application/json",
            width="content",
        )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. Memory timeline
# ---------------------------------------------------------------------------


def render_timeline() -> None:
    conn = open_conn()
    try:
        page_header(
            "Memory Timeline",
            "Distinguish valid time (when true in the world) from transaction time (when "
            "MemoryMesh recorded it). Superseded and retracted facts remain inspectable.",
            "bitemporal history",
        )
        subject_rows = conn.execute(
            "SELECT DISTINCT se.label FROM facts f JOIN entities se ON se.entity_id=f.subject_id "
            "WHERE f.project_id=? ORDER BY se.label",
            (PROJECT,),
        ).fetchall()
        subjects = [row["label"] for row in subject_rows]
        bounds = conn.execute(
            "SELECT MIN(valid_from) AS min_vf, MIN(substr(recorded_at,1,10)) AS min_rec, "
            "MAX(valid_from) AS max_vf, MAX(substr(recorded_at,1,10)) AS max_rec "
            "FROM facts WHERE project_id=?",
            (PROJECT,),
        ).fetchone()
        candidates_min = [d for d in (bounds["min_vf"], bounds["min_rec"]) if d]
        candidates_max = [d for d in (bounds["max_vf"], bounds["max_rec"], date.today().isoformat()) if d]
        default_start = date.fromisoformat(min(candidates_min)) if candidates_min else date(2026, 10, 1)
        default_end = date.fromisoformat(max(candidates_max)) if candidates_max else date.today()

        col1, col2, col3, col4 = st.columns([1.2, 1, 1, 1])
        entity_choice = col1.selectbox("Subject", ["All subjects"] + subjects, key="timeline_entity")
        start = col2.date_input("Start", value=default_start, key="timeline_start")
        end = col3.date_input("End", value=default_end, key="timeline_end")
        show_retracted = col4.checkbox("Show retracted", value=True, key="timeline_retracted")
        order_choice = st.segmented_control(
            "Axis & order",
            ["Valid time", "Transaction time"],
            default="Valid time",
            key="timeline_order",
            help="Valid time = when a claim was true in the world. Transaction time = when "
            "MemoryMesh recorded it. These are separate axes.",
        ) or "Valid time"

        axis = "transaction" if order_choice == "Transaction time" else "valid"
        facts = timeline(
            conn,
            PROJECT,
            entity=None if entity_choice == "All subjects" else entity_choice,
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            axis=axis,
        )
        if not show_retracted:
            facts = [fact for fact in facts if fact["status"] != "retracted"]

        tab_facts, tab_snapshot, tab_audit = st.tabs(
            ["Fact timeline", "Bitemporal snapshot", "Audit log"]
        )
        with tab_facts:
            st.caption(
                f"{len(facts)} fact(s) in the selected {axis} window · ordered by "
                f"{order_choice.lower()}."
            )
            if not facts:
                st.markdown(
                    "<div class='empty'>No facts in this window. Widen the dates or seed the demo.</div>",
                    unsafe_allow_html=True,
                )
            known = {fact["fact_id"]: fact for fact in facts}

            def _related(fact: dict, key: str) -> dict | None:
                target = fact.get(key)
                if not target:
                    return None
                return known.get(target) or get_fact(conn, target)

            items = []
            for fact in facts:
                dot = STATUS_COLORS.get(fact["status"], "#8b949e")
                sources = ", ".join(
                    f"<code>{esc(source)}</code>" for source in fact.get("sources", [])
                ) or "—"
                previous = _related(fact, "supersedes_fact_id")
                successor = _related(fact, "superseded_by_fact_id")
                transition = ""
                if previous:
                    transition += (
                        f"<div class='fact-meta'><b style='color:var(--muted)'>Previous belief:</b> "
                        f"{esc(previous['object_label'])} (valid {esc(previous['valid_from'])} → "
                        f"{esc(previous['valid_to'] or 'open')}, entered "
                        f"{esc(fmt_ts(previous.get('recorded_at')))})</div>"
                    )
                if successor:
                    transition += (
                        f"<div class='fact-meta'><b style='color:var(--muted)'>Changed to:</b> "
                        f"{esc(successor['object_label'])} from {esc(successor['valid_from'])} "
                        f"(entered {esc(fmt_ts(successor.get('recorded_at')))})</div>"
                    )
                why = ""
                if fact["status"] == "superseded":
                    prov = fact_provenance(conn, fact["fact_id"])
                    reason = (prov or {}).get("arbitration", {}).get("reason") or (
                        "A later claim replaced this value from its valid-from date."
                    )
                    why = (
                        "<div class='fact-meta'><b style='color:var(--muted)'>Why superseded:</b> "
                        f"{esc(reason)}</div>"
                    )
                elif fact["status"] == "retracted":
                    prov = fact_provenance(conn, fact["fact_id"])
                    reason = (prov or {}).get("arbitration", {}).get("reason") or (
                        "A human reviewer selected another claim."
                    )
                    why = (
                        "<div class='fact-meta'><b style='color:var(--muted)'>Why retracted:</b> "
                        f"{esc(reason)}</div>"
                    )
                excerpt = ""
                if fact.get("evidence"):
                    first = fact["evidence"][0]
                    if first.get("excerpt"):
                        excerpt = (
                            "<div style='font-size:12px;color:var(--muted);margin-top:5px;font-style:italic'>"
                            f"“{esc(first['excerpt'])}”</div>"
                        )
                items.append(
                    html_block(
                        f"""
                        <div class="tl-item">
                          <div class="tl-dot" style="background:{dot}"></div>
                          <div class="tl-card">
                            <div class="tl-date">valid {esc(fact['valid_from'])} → {esc(fact['valid_to'] or 'open')}
                              · entered {esc(fmt_ts(fact.get('recorded_at')))}</div>
                            <div class="tl-title">{esc(fact['statement'])}</div>
                            <div style="margin-top:6px;display:flex;align-items:center;gap:7px;flex-wrap:wrap">
                              {status_badge(fact['status'])}
                              <span class="scope">{esc(scope_text(fact.get('scope') or {}))}</span>
                              <span class="scope">confidence {float(fact['confidence']):.2f}</span>
                              <span class="scope">authority {float(fact['authority']):.2f}</span>
                              <span class="mono" style="font-size:12px;color:var(--dim)">{esc(fact['fact_id'])}</span>
                            </div>
                            {time_axes_html(fact)}
                            {transition}
                            {why}
                            <div class="tl-src">Sources: {sources}</div>
                            {excerpt}
                          </div>
                        </div>
                        """
                    )
                )
            if items:
                st.markdown(
                    html_block("<div class='tl'>" + "\n".join(items) + "</div>"),
                    unsafe_allow_html=True,
                )

            if facts:
                section(
                    "Inspect a fact",
                    "Open the complete provenance chain: source document, source date, "
                    "entered date, extracted claim, decision and related history.",
                )
                fact_ids = [fact["fact_id"] for fact in facts]
                lookup = {fact["fact_id"]: fact["statement"] for fact in facts}
                selected = st.selectbox(
                    "Fact version",
                    fact_ids,
                    format_func=lambda fid: lookup.get(fid, fid),
                    key="timeline_fact_select",
                )
                if selected:
                    provenance_expander(
                        conn, selected, lookup.get(selected, selected), key_prefix="tl_prov"
                    )

        with tab_snapshot:
            section(
                "Bitemporal comparison: Valid time vs. Transaction time",
                "Compare what was true in the real world (as of) against what MemoryMesh had "
                "recorded and believed (as known) on the exact same date.",
            )
            presets = ["2026-10-05", "2026-10-12", "2026-10-20", "2026-10-22", "2026-10-25"]
            pcols = st.columns(len(presets))
            for idx, pdate in enumerate(presets):
                if pcols[idx].button(pdate, key=f"snap_preset_{pdate}", width="stretch"):
                    st.session_state["snap_date"] = date.fromisoformat(pdate)
                    st.rerun()
            if "snap_date" not in st.session_state:
                st.session_state["snap_date"] = date(2026, 10, 12)
            snap_date = st.date_input("Checkpoint date", key="snap_date").isoformat()
            subj_filter = None if entity_choice == "All subjects" else entity_choice
            world_facts = as_of_facts(conn, PROJECT, as_of=snap_date, subject=subj_filter)
            belief_facts = as_known_facts(conn, PROJECT, as_known=snap_date, subject=subj_filter)

            left_col, right_col = st.columns(2)
            with left_col:
                st.markdown(
                    f"**Valid time · `as_of = {snap_date}`**  \n"
                    "<span style='font-size:12px;color:var(--muted)'>What was true in the real world on this date.</span>",
                    unsafe_allow_html=True,
                )
                if not world_facts:
                    st.markdown("<div class='empty'>No facts valid on this date.</div>", unsafe_allow_html=True)
                for fact in world_facts:
                    fact_card(fact, show_evidence=False)
            with right_col:
                st.markdown(
                    f"**Transaction time · `as_known = {snap_date}`**  \n"
                    "<span style='font-size:12px;color:var(--muted)'>What MemoryMesh had recorded and believed by this date.</span>",
                    unsafe_allow_html=True,
                )
                if not belief_facts:
                    st.markdown("<div class='empty'>No facts known to MemoryMesh on this date.</div>", unsafe_allow_html=True)
                for fact in belief_facts:
                    fact_card(fact, show_evidence=False)

        with tab_audit:
            chain_ok, bad_seq = verify_chain(conn)
            if chain_ok:
                st.success("Event chain verified. Each event hash commits to the previous event.")
            else:
                st.error(f"Event chain broken at sequence {bad_seq}.")
            events = recent_events(conn, PROJECT, limit=60)
            st.caption(f"Showing the latest {len(events)} event(s).")
            event_rows = []
            for event in events:
                event_rows.append(
                    {
                        "seq": event["seq"],
                        "event": event["event_type"],
                        "aggregate": f"{event['aggregate_type']}:{event['aggregate_id'][-12:]}",
                        "actor": event["actor"],
                        "recorded_at": fmt_ts(event["recorded_at"]),
                        "hash": event["hash"][:12],
                    }
                )
            render_table(
                event_rows,
                [
                    ("seq", "#"),
                    ("event", "Event"),
                    ("aggregate", "Aggregate"),
                    ("actor", "Actor"),
                    ("recorded_at", "Entered MemoryMesh"),
                    ("hash", "Hash"),
                ],
            )
            with st.expander("Inspect latest event payloads", expanded=False):
                for event in events[:12]:
                    st.markdown(
                        f"**#{event['seq']} {event['event_type']}** · {esc(fmt_ts(event['recorded_at']))}  \n"
                        f"`{json.dumps(event['payload'], ensure_ascii=False)}`"
                    )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 5. Ask memory
# ---------------------------------------------------------------------------


def render_ask() -> None:
    conn = open_conn()
    try:
        page_header(
            "Ask Memory",
            "Context-aware retrieval over recorded facts. Every answer cites its fact and "
            "source, and contested claims stay visible.",
            "retrieval, not generation",
        )
        examples = [
            "What runtime does the production backend use?",
            "What does the legacy worker use?",
            "What cache does production use?",
            "Is production still on Python 3.10?",
        ]
        st.caption("Try a question:")
        example_cols = st.columns(2)
        for i, example in enumerate(examples):
            if example_cols[i % 2].button(example, key=f"ask_example_{i}", width="stretch"):
                st.session_state["ask_question"] = example
                st.session_state["ask_run_now"] = True
                st.rerun()

        question = st.text_input(
            "Question",
            key="ask_question",
            placeholder="e.g. What runtime does the production backend use?",
        )
        col1, col2, col3, col4 = st.columns([1.5, 1, 1, 1])
        context = col1.radio(
            "Time context",
            ["Current belief", "As of (valid time)", "As known (transaction time)"],
            horizontal=True,
            key="ask_context",
        )
        as_of = None
        as_known = None
        if context == "As of (valid time)":
            as_of = col2.date_input("As of", value=date(2026, 10, 5), key="ask_as_of").isoformat()
        elif context == "As known (transaction time)":
            as_known = col2.date_input(
                "As known on", value=date(2026, 10, 18), key="ask_as_known"
            ).isoformat()
        env_choice = col3.selectbox(
            "Environment", ["Auto-detect", "production", "staging", "development", "test"], key="ask_env"
        )
        include_contested = col4.checkbox("Include contested", value=True, key="ask_contested")

        run_search = st.button("Ask Memory", type="primary", key="ask_button") or st.session_state.pop("ask_run_now", False)
        if run_search:
            result = search(
                conn,
                PROJECT,
                question=question,
                as_of=as_of,
                as_known=as_known,
                scope=None if env_choice == "Auto-detect" else env_choice,
                include_contested=include_contested,
            )
            st.session_state["ask_result"] = result
            st.session_state["ask_asked"] = question

        result = st.session_state.get("ask_result")
        if not result:
            st.markdown(
                "<div class='empty'>Ask a question, or pick one of the examples above. "
                "MemoryMesh answers only from recorded facts with evidence.</div>",
                unsafe_allow_html=True,
            )
            return

        st.caption(f"Showing the answer for: “{st.session_state.get('ask_asked') or result.get('question')}”")
        with st.container(border=True):
            st.markdown(result.get("answer", ""))

        filters = result.get("filters", {})
        chips = [f"mode: {result.get('mode')}"]
        if filters.get("env"):
            chips.append(f"scope: {filters['env']}")
        if filters.get("as_of"):
            chips.append(f"valid on {filters['as_of']}")
        if filters.get("as_known"):
            chips.append(f"known on {filters['as_known']}")
        chips.append("contested included" if filters.get("include_contested") else "contested excluded")
        st.markdown(
            " ".join(f"<span class='scope'>{esc(chip)}</span>" for chip in chips),
            unsafe_allow_html=True,
        )

        if result.get("matched_entities"):
            st.caption(
                "Matched entities: "
                + ", ".join(entity["label"] for entity in result["matched_entities"])
            )

        section("Supporting facts", "Ranked by relevance, confidence, authority, recency and corroboration.")
        for idx, fact in enumerate(result.get("facts", [])):
            fact_card(fact)
            provenance_expander(
                conn,
                fact["fact_id"],
                f"{fact['subject_label']} {fact['predicate_label']} {fact['object_label']}",
                key_prefix=f"ask_prov_{idx}",
            )
            with st.expander(f"Scoring breakdown · {fact['fact_id']}", expanded=False):
                render_table(
                    [
                        {"component": key.replace("_", " "), "value": value}
                        for key, value in (fact.get("score_parts") or {}).items()
                    ],
                    [("component", "Component"), ("value", "Value")],
                )
                st.caption(f"Total score: {fact.get('score')}")

        if not result.get("facts"):
            suggestions = result.get("suggestions") or []
            if suggestions:
                st.markdown("**Available subjects and predicates:** " + ", ".join(suggestions))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 6. Repository intelligence
# ---------------------------------------------------------------------------


def render_repo_intelligence() -> None:
    conn = open_conn()
    try:
        page_header(
            "Repository Intelligence",
            "Ingest GitHub or local repositories incrementally, explore structural code/doc "
            "graphs, analyze blast-radius impact, ask cited questions, and compare commits.",
            "AST + FTS5 + Bitemporal",
        )
        repos = conn.execute(
            "SELECT * FROM repositories ORDER BY updated_at DESC"
        ).fetchall()
        repo_projects = [r["project_id"] for r in repos]
        selected_repo_proj = PROJECT if PROJECT in repo_projects else (repo_projects[0] if repo_projects else PROJECT)

        tab_ing, tab_exp, tab_qa, tab_imp, tab_cmp = st.tabs(
            [
                "Ingest Repository",
                "Codebase Explorer & Graph",
                "Ask Repository",
                "Impact Analysis",
                "Commit Comparison & History",
            ]
        )

        with tab_ing:
            section(
                "Connect GitHub or local repository",
                "Public GitHub repositories require no token. Tokens stay in memory and are scrubbed from logs.",
            )
            src = st.text_input(
                "GitHub URL or local path",
                value="https://github.com/django/django",
                key="repo_src_input",
            )
            c_meta1, c_meta2 = st.columns([1, 2])
            token_in = c_meta2.text_input(
                "Optional GitHub token (private repos / higher rate limit)",
                type="password",
                key="repo_tok_input",
            )
            if c_meta1.button("Fetch repo metadata & branches", key="repo_fetch_meta"):
                try:
                    spec = parse_repo_source(src)
                    if spec.source_kind == "github" and spec.owner and spec.repo_name:
                        meta = fetch_github_metadata(spec.owner, spec.repo_name, token=token_in or None)
                        st.session_state["repo_meta_preview"] = meta
                    else:
                        st.session_state["repo_meta_preview"] = {"full_name": spec.slug, "branches": ["local"], "default_branch": "local"}
                except Exception as exc:
                    st.error(f"Metadata lookup failed: {exc}")

            meta_prev = st.session_state.get("repo_meta_preview")
            if meta_prev:
                br_list = meta_prev.get("branches") or []
                st.caption(
                    f"{meta_prev.get('full_name')} · default branch: `{meta_prev.get('default_branch')}` · "
                    f"branches detected: {', '.join(br_list[:8]) or 'main'}"
                )

            c1, c2, c3, c4 = st.columns(4)
            br_default = (meta_prev or {}).get("default_branch") or ""
            branch_in = c1.text_input("Branch (blank = default)", value=br_default, key="repo_branch_in")
            commit_in = c2.text_input("Commit SHA (optional)", value="", key="repo_commit_in")
            max_files_in = int(c3.number_input("Max files", min_value=10, max_value=10000, value=600, step=100, key="repo_max_files"))
            max_kb_in = int(c4.number_input("Max file KB", min_value=16, max_value=2048, value=512, step=64, key="repo_max_kb"))
            path_filter = st.text_input("Optional subpath filter (comma-separated, e.g. django/http,django/db)", key="repo_subpath")
            use_api_emb = st.checkbox("Use Gemini embeddings when GEMINI_API_KEY is set", value=False, key="repo_api_emb")

            if st.button("Ingest repository into MemoryMesh", type="primary", key="repo_ingest_btn"):
                prog = st.progress(0.0, text="Preparing repository...")
                try:
                    inc_paths = tuple(p.strip() for p in path_filter.split(",") if p.strip())
                    cfg = PreprocessConfig(
                        max_files=max_files_in,
                        max_file_bytes=max_kb_in * 1024,
                        include_paths=inc_paths,
                    )
                    res = ingest_repository(
                        conn,
                        src,
                        branch=branch_in.strip() or None,
                        commit_sha=commit_in.strip() or None,
                        token=token_in.strip() or None,
                        config=cfg,
                        use_api_embeddings=use_api_emb,
                        progress_cb=lambda _st, msg, pct: prog.progress(min(1.0, max(0.0, float(pct))), text=msg),
                    )
                    st.session_state["last_repo_ingest"] = res
                    st.session_state["active_project"] = res["project_id"]
                    st.rerun()
                except Exception as exc:
                    st.error(f"Repository ingestion failed: {exc}")

            last_repo = st.session_state.get("last_repo_ingest")
            if last_repo:
                metric_row(
                    [
                        ("Files processed", last_repo["files_selected"], f"{last_repo['unchanged_files_skipped']} cached skipped"),
                        ("Symbols", last_repo["symbols_extracted"], f"{last_repo['parse_errors']} parse errors"),
                        ("Relationships", last_repo["relationships_extracted"], f"{last_repo['facts_written']} facts written"),
                        ("Provenance", f"{last_repo['provenance_coverage_pct']}%", f"in {last_repo['duration_sec']}s"),
                    ]
                )
                st.json(
                    {
                        "repo": last_repo["repo"],
                        "commit_sha": last_repo["commit_sha"],
                        "branch": last_repo["branch"],
                        "status": last_repo["status"],
                        "files_discovered": last_repo["files_discovered"],
                        "files_skipped": last_repo["files_skipped"],
                        "languages": last_repo["languages"],
                        "facts_duplicates": last_repo["facts_duplicates"],
                        "facts_expired": last_repo["facts_expired"],
                        "chain_verified": last_repo["chain_verified"],
                    }
                )

        if not repo_projects:
            for tab in (tab_exp, tab_qa, tab_imp, tab_cmp):
                with tab:
                    st.info("No repository snapshots ingested yet. Use **Ingest Repository** to index a GitHub or local repository.")
            return

        active_repo = st.selectbox(
            "Target ingested repository",
            repo_projects,
            index=repo_projects.index(selected_repo_proj),
            key="repo_target_select",
        )

        with tab_exp:
            section("Lazy Subgraph Explorer & Provenance", "Filter by path prefix or focus entity to explore large repositories cleanly.")
            ec1, ec2, ec3 = st.columns([1.4, 1, 1])
            exp_path = ec1.text_input("Path / module prefix filter", key="exp_path_prefix", placeholder="e.g. auth/ or http")
            exp_focus_q = ec2.text_input("Focus entity filter", key="exp_focus_q", placeholder="e.g. HttpRequest")
            exp_max_nodes = int(ec3.slider("Max nodes", 30, 300, 120, 15, key="exp_max_nodes"))
            focus_id = None
            if exp_focus_q.strip():
                row = conn.execute(
                    "SELECT entity_id FROM entities WHERE project_id=? AND label LIKE ? ORDER BY length(label) LIMIT 1",
                    (active_repo, f"%{exp_focus_q.strip()}%"),
                ).fetchone()
                if row:
                    focus_id = row["entity_id"]
            sub = project_subgraph(
                conn,
                active_repo,
                max_nodes=exp_max_nodes,
                max_edges=exp_max_nodes * 2,
                focus_entity_id=focus_id,
                path_prefix=exp_path.strip() or None,
            )
            st.caption(
                f"Showing {sub['graph'].number_of_nodes()} of {sub['total_nodes']} nodes and "
                f"{sub['graph'].number_of_edges()} of {sub['total_edges']} edges."
            )
            if sub["graph"].number_of_nodes():
                rendered = graph_html(sub["graph"], height=560)
                if hasattr(st, "iframe"):
                    st.iframe(rendered, height=600)
                else:
                    components.html(rendered, height=600, scrolling=False)

        with tab_qa:
            section("Ask Repository", "Hybrid FTS5 + embedding + structural retrieval citing exact paths and lines.")
            rq = st.text_input("Repository question", key="repo_qa_q", placeholder="e.g. How does request routing or authentication work?")
            rq_ai = st.checkbox("Use Gemini synthesis when configured", value=True, key="repo_qa_ai")
            if st.button("Ask Repository", type="primary", key="repo_qa_btn") and rq.strip():
                ans = ask_repository(conn, active_repo, rq, use_ai=rq_ai)
                st.session_state["repo_qa_ans"] = ans
            ans = st.session_state.get("repo_qa_ans")
            if ans:
                with st.container(border=True):
                    st.markdown(ans["answer"])
                st.caption(f"Provider: {ans.get('provider')} · {len(ans.get('facts', []))} facts · {len(ans.get('chunks', []))} chunks cited")

        with tab_imp:
            section("Change Impact Analysis", "Trace callers, importers, subclasses, tests, and config dependencies.")
            imp_target = st.text_input("File, class, or function name", key="repo_imp_target", placeholder="e.g. BaseHandler or verify_password")
            imp_depth = int(st.slider("Traversal hops", 1, 5, 3, key="repo_imp_depth"))
            if st.button("Analyze impact", type="primary", key="repo_imp_btn") and imp_target.strip():
                st.session_state["repo_imp_res"] = analyze_impact(conn, active_repo, imp_target, max_depth=imp_depth)
            imp_res = st.session_state.get("repo_imp_res")
            if imp_res:
                st.caption(f"Matched {len(imp_res['seeds'])} seed(s), {len(imp_res['dependents'])} dependent(s), {len(imp_res['tests'])} test link(s), {len(imp_res['configs'])} config link(s).")
                if imp_res["dependents"]:
                    render_table(
                        [
                            {"hop": d["hop"], "caller": d["label"], "rel": d["relation"], "target": d["target"], "cite": ", ".join(d["citations"])}
                            for d in imp_res["dependents"][:40]
                        ],
                        [("hop", "Hop"), ("caller", "Dependent"), ("rel", "Relation"), ("target", "Target"), ("cite", "Source & Lines")],
                    )

        with tab_cmp:
            section("Commit Comparison & Historical Snapshots", "Compare extracted beliefs and modified files across commits.")
            snaps = list_repo_snapshots(conn, active_repo)
            if snaps:
                render_table(
                    [
                        {
                            "sha": s["commit_sha"][:12],
                            "branch": s["branch"],
                            "date": s["commit_date"],
                            "status": s["status"],
                            "files": s["files_processed"],
                            "symbols": s["symbols_extracted"],
                            "rels": s["relationships_extracted"],
                            "sec": s["duration_sec"],
                        }
                        for s in snaps[:15]
                    ],
                    [("sha", "Commit"), ("branch", "Branch"), ("date", "Date"), ("status", "Status"), ("files", "Files"), ("symbols", "Symbols"), ("rels", "Relations"), ("sec", "Sec")],
                )
            if len(snaps) >= 2:
                shas = [s["commit_sha"] for s in snaps]
                cc1, cc2, cc3 = st.columns(3)
                sha_a = cc1.selectbox("Baseline commit A", shas, index=1, format_func=lambda x: x[:12], key="cmp_sha_a")
                sha_b = cc2.selectbox("Target commit B", shas, index=0, format_func=lambda x: x[:12], key="cmp_sha_b")
                mod_flt = cc3.text_input("Module filter", key="cmp_mod_flt", placeholder="e.g. auth")
                if st.button("Compare snapshots", key="cmp_btn"):
                    st.session_state["cmp_res"] = compare_snapshots(conn, active_repo, sha_a, sha_b, module_filter=mod_flt or None)
                cmp_res = st.session_state.get("cmp_res")
                if cmp_res:
                    st.markdown(f"**Modified files:** {', '.join(cmp_res['modified_files']) or 'none matching filter'}")
                    st.caption(f"{len(cmp_res['added'])} added/updated facts · {len(cmp_res['expired'])} expired historical facts")
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

if page == "Overview":
    render_overview()
elif page == "Ingest Knowledge":
    render_ingest()
elif page == "Repository Intelligence":
    render_repo_intelligence()
elif page == "Knowledge Graph":
    render_graph()
elif page == "Memory Timeline":
    render_timeline()
elif page == "Ask Memory":
    render_ask()
