"""Generate MemoryMesh backend documentation (.docx with visual flow diagrams + PNG assets).

Uses only Python stdlib + Pillow (PIL) + bundled Helvetica fonts.
"""

from __future__ import annotations

import json
import textwrap
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = ROOT / "helvetica-255"
MEDIA_DIR = ROOT / "docs" / "diagrams"
OUT_DOCX = ROOT / "BACKEND_ARCHITECTURE_AND_WORKFLOW.docx"
BENCH_JSON = ROOT / "data" / "phase1_benchmarks.json"


def _load_font(bold: bool = False, size: int = 20) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fname = "Helvetica-Bold.ttf" if bold else "Helvetica.ttf"
    fpath = FONTS_DIR / fname
    if fpath.exists():
        return ImageFont.truetype(str(fpath), size=size)
    return ImageFont.load_default()


def _box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    title: str,
    lines: list[str],
    fill: str = "#161B26",
    outline: str = "#FF4DA6",
    title_color: str = "#FFFFFF",
    body_color: str = "#CBD5E1",
    badge: str | None = None,
    badge_bg: str = "#FF4DA6",
) -> None:
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle([x1 + 3, y1 + 4, x2 + 3, y2 + 4], radius=12, fill="#07090E")
    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill=fill, outline=outline, width=2)
    f_title = _load_font(bold=True, size=20)
    f_body = _load_font(bold=False, size=16)
    f_badge = _load_font(bold=True, size=13)

    ty = y1 + 14
    if badge:
        bw = int(draw.textlength(badge, font=f_badge)) + 16
        draw.rounded_rectangle([x1 + 14, ty, x1 + 14 + bw, ty + 22], radius=6, fill=badge_bg)
        draw.text((x1 + 22, ty + 3), badge, fill="#0B0E14", font=f_badge)
        ty += 28

    draw.text((x1 + 14, ty), title, fill=title_color, font=f_title)
    cy = ty + 28
    max_chars = max(18, int((x2 - x1 - 28) / 8.5))
    for line in lines:
        for wrapped in textwrap.wrap(line, width=max_chars) or [""]:
            if cy + 20 > y2 - 10:
                break
            draw.text((x1 + 14, cy), wrapped, fill=body_color, font=f_body)
            cy += 21


def _arrow(
    draw: ImageDraw.ImageDraw,
    p1: tuple[int, int],
    p2: tuple[int, int],
    color: str = "#94A3B8",
    label: str | None = None,
    width: int = 3,
) -> None:
    x1, y1 = p1
    x2, y2 = p2
    draw.line([(x1, y1), (x2, y2)], fill=color, width=width)
    dx, dy = x2 - x1, y2 - y1
    length = max((dx * dx + dy * dy) ** 0.5, 1.0)
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    tip = (x2, y2)
    left = (int(x2 - 12 * ux + 6 * px), int(y2 - 12 * uy + 6 * py))
    right = (int(x2 - 12 * ux - 6 * px), int(y2 - 12 * uy - 6 * py))
    draw.polygon([tip, left, right], fill=color)
    if label:
        f = _load_font(bold=True, size=14)
        mx, my = (x1 + x2) // 2, (y1 + y2) // 2
        tw = int(draw.textlength(label, font=f))
        draw.rounded_rectangle([mx - tw // 2 - 6, my - 12, mx + tw // 2 + 6, my + 10], radius=5, fill="#0D1117", outline=color)
        draw.text((mx - tw // 2, my - 9), label, fill="#F8FAFC", font=f)


def _header(draw: ImageDraw.ImageDraw, w: int, title: str, subtitle: str) -> None:
    draw.rectangle([0, 0, w, 86], fill="#111622")
    draw.line([(0, 86), (w, 86)], fill="#FF4DA6", width=2)
    draw.text((34, 18), title, fill="#FFFFFF", font=_load_font(bold=True, size=28))
    draw.text((34, 53), subtitle, fill="#94A3B8", font=_load_font(bold=False, size=17))


def render_arch_diagram(path: Path) -> None:
    W, H = 1600, 980
    img = Image.new("RGB", (W, H), "#0B0E14")
    d = ImageDraw.Draw(img)
    _header(
        d,
        W,
        "MemoryMesh Backend Architecture — End-to-End Flow",
        "Dual-path ingestion (Team Claims + Git Repositories) -> Policy & Ledger -> Bitemporal Graph & Hybrid Search",
    )

    # Row 1: Inputs -> Ingestion Gate
    _box(
        d, (40, 120, 420, 305),
        "1A. Team Knowledge Inputs",
        [
            "• Structured claims (subject, predicate, object)",
            "• Plain engineering prose (ADRs, Slack notes)",
            "• Graphify graph.json imports (graphify.py)",
            "• Rule-based or optional Gemini extraction",
        ],
        outline="#38BDF8", badge="ENTRY A", badge_bg="#38BDF8",
    )
    _box(
        d, (40, 345, 420, 560),
        "1B. Repository Inputs (Phase 1)",
        [
            "• Public/Private GitHub URL or Local Git path",
            "• git_connector.py: metadata, shallow clone, commit diff",
            "• preprocess.py: .gitignore, binary/vendor skip, limits",
            "• Parallel parsers: Python AST, JS/TS, Go, Java, Docs/YAML",
        ],
        outline="#FF4DA6", badge="ENTRY B", badge_bg="#FF4DA6",
    )

    # Center Engine
    _box(
        d, (490, 120, 1070, 360),
        "2. Policy, Arbitration & Incremental Delta Gate",
        [
            "• models.py & clock.py: strict UTC ISO + valid-time normalization",
            "• policy.py (policies.yaml): exclusive vs multi-valued predicate rules",
            "• store.py: fuzzy/exact entity matching, evidence gate (no source = REJECT)",
            "• repo/ingestor.py: SHA-256 file cache skip & expire_facts() on commits",
            "• arbitration.py: 5-factor conflict scoring (manual resolution by default)",
        ],
        fill="#141A29", outline="#F59E0B", badge="CORE LOGIC", badge_bg="#F59E0B",
    )

    # Persistence Layer
    _box(
        d, (490, 410, 1070, 695),
        "3. SQLite Single-File Storage (Schema v2, WAL Mode)",
        [
            "Append-Only Truth Ledger (events.py):",
            "  • SHA-256 hash-chained events (ENTITY_CREATED, FACT_ASSERTED, SUPERCEDED, RESOLVED)",
            "Bitemporal & Conflict Tables (001_init.sql):",
            "  • entities, entity_aliases, facts (valid_from/to + recorded_at), evidence, conflicts",
            "Repository Intelligence Indexes (002_repo_intelligence.sql):",
            "  • repositories, repo_snapshots, repo_file_cache, code_chunks + FTS5 + vector blobs",
        ],
        fill="#111827", outline="#10B981", badge="SOURCE OF TRUTH", badge_bg="#10B981",
    )

    # Right Output Layer
    _box(
        d, (1140, 120, 1560, 325),
        "4A. Bitemporal Time-Travel (query.py)",
        [
            "• Current belief: asserted / confirmed / contested",
            "• as_of(date): what was true in the real world",
            "• as_known(ts): what MemoryMesh knew at timestamp",
            "• Full fact & entity provenance + event audit chain",
        ],
        outline="#38BDF8", badge="TIME TRAVEL", badge_bg="#38BDF8",
    )
    _box(
        d, (1140, 355, 1560, 560),
        "4B. Graph & Graphify Interop (graph.py / export.py)",
        [
            "• NetworkX MultiDiGraph + Cytoscape JSON",
            "• Lazy project_subgraph() (SQL-bounded for large repos)",
            "• Status filters: current, historical, superseded, contested",
            "• Round-trip Graphify graph.json export + hyperedges",
        ],
        outline="#FF4DA6", badge="KNOWLEDGE GRAPH", badge_bg="#FF4DA6",
    )
    _box(
        d, (1140, 590, 1560, 815),
        "4C. Hybrid Code Q&A & Impact (repo_query.py / ai.py)",
        [
            "• FTS5 BM25 keyword search + 256-dim cosine similarity",
            "• Multi-hop graph traversal + commit snapshot diffing",
            "• Explicit Insufficient-Evidence guard (never guesses)",
            "• Deterministic offline answer or optional Gemini synthesis",
        ],
        outline="#10B981", badge="INTELLIGENCE", badge_bg="#10B981",
    )

    # Bottom Callout
    _box(
        d, (40, 745, 1070, 925),
        "5. Security, Determinism & Ledger Guarantees",
        [
            "• Local-first & zero-lock-in: 100% functional offline; GEMINI_API_KEY and GITHUB_TOKEN are optional.",
            "• Secret redaction: redact_secrets() scrubs bearer/PAT/API tokens from errors, logs, and DB rows.",
            "• Tamper detection: verify_chain() recomputes SHA-256 hashes over the full event ledger from GENESIS.",
        ],
        fill="#131620", outline="#64748B",
    )

    _arrow(d, (420, 210), (490, 210), color="#38BDF8")
    _arrow(d, (420, 445), (490, 290), color="#FF4DA6", label="Candidates")
    _arrow(d, (780, 360), (780, 410), color="#10B981", label="Atomic TX")
    _arrow(d, (1070, 470), (1140, 230), color="#38BDF8")
    _arrow(d, (1070, 520), (1140, 460), color="#FF4DA6")
    _arrow(d, (1070, 620), (1140, 700), color="#10B981")

    img.save(path)


def render_arbitration_diagram(path: Path) -> None:
    W, H = 1600, 940
    img = Image.new("RGB", (W, H), "#0B0E14")
    d = ImageDraw.Draw(img)
    _header(
        d,
        W,
        "Workflow 1 — 6-Outcome Ingestion & Conflict Arbitration Logic",
        "How store.py and arbitration.py turn incoming claims into facts without silently deleting history",
    )

    _box(d, (40, 130, 340, 275), "Incoming CandidateFact", [
        "Subject, Predicate, Object, Scope,",
        "Valid Dates, Confidence, Evidence[]",
    ], outline="#38BDF8", badge="INPUT", badge_bg="#38BDF8")

    _box(d, (400, 130, 700, 275), "Step 1: Evidence Check", [
        "Does claim have >= 1 Evidence",
        "with a non-empty source URI?",
    ], outline="#F59E0B", badge="GATE 1", badge_bg="#F59E0B")

    _box(d, (770, 130, 1080, 275), "Step 2: Entity & Key Lookup", [
        "Normalize/alias/fuzzy-resolve entity.",
        "Hash subject+pred+obj+scope+ev_hash.",
    ], outline="#F59E0B", badge="GATE 2", badge_bg="#F59E0B")

    _box(d, (1150, 130, 1550, 275), "Step 3: Predicate Policy", [
        "Check policies.yaml cardinality:",
        "Multi-valued ('many') vs Exclusive ('one').",
    ], outline="#F59E0B", badge="GATE 3", badge_bg="#F59E0B")

    # Reject & Duplicate boxes row 2
    _box(d, (400, 340, 700, 475), "Outcome: REJECT", [
        "No unsupported claims stored.",
        "Recorded in ingest_results + ledger.",
    ], fill="#241219", outline="#EF4444", badge="NO EVIDENCE", badge_bg="#EF4444")

    _box(d, (770, 340, 1080, 475), "Outcome: DUPLICATE", [
        "Same idempotency key already present.",
        "Strict no-op: 0 facts & 0 events written.",
    ], fill="#151B26", outline="#64748B", badge="IDEMPOTENT", badge_bg="#94A3B8")

    _box(d, (1150, 340, 1550, 475), "Outcome: ADD / COEXIST", [
        "First claim on subject -> ADD.",
        "Multi-valued / distinct scope -> COEXIST.",
    ], fill="#10211B", outline="#10B981", badge="NON-EXCLUSIVE", badge_bg="#10B981")

    # Row 3: Exclusive overlap paths
    _box(d, (60, 560, 480, 730), "Same Subject + Exclusive Predicate + Overlapping Time?", [
        "Two branches when an active claim already exists",
        "with a DIFFERENT value (e.g. Python 3.10 vs 3.12):",
        "• Explicit change flag ('migrated to', change_mode) ->",
        "• Competing / uncoordinated assertion ->",
    ], fill="#141A29", outline="#FF4DA6", badge="OVERLAP BRANCH", badge_bg="#FF4DA6")

    _box(d, (550, 540, 1010, 710), "Outcome: SUPERSEDE", [
        "Old fact is NOT deleted — status becomes 'superseded',",
        "valid_to is closed cleanly to new valid_from, and",
        "supersedes_fact_id links full version history.",
    ], fill="#22121F", outline="#FF4DA6", badge="VERSIONED", badge_bg="#FF4DA6")

    _box(d, (550, 735, 1010, 900), "Outcome: CONFLICT", [
        "Both claims stay visible as 'contested' inside one",
        "open conflict (conflict_members). Additional competing",
        "claims join the same conflict (CONFLICT_EXPANDED).",
    ], fill="#261A10", outline="#F59E0B", badge="CONTESTED", badge_bg="#F59E0B")

    _box(d, (1080, 555, 1550, 900), "Step 4: Arbitration & Human Review", [
        "arbitration.py scores each claim on 5 weighted factors:",
        "  1. Source Authority (ADR > code > chat)",
        "  2. Recency (newer valid/source date)",
        "  3. Extractor Confidence (0.0 - 1.0)",
        "  4. Corroboration (independent evidence count)",
        "  5. Specificity (scoped vs generic)",
        "Policy: auto_resolve = false -> Human chooses",
        "'Resolve conflict' (winner confirmed, loser retracted)",
        "or 'Keep unresolved' (audit event logged).",
    ], fill="#131926", outline="#38BDF8", badge="EXPLAINABLE", badge_bg="#38BDF8")

    _arrow(d, (340, 200), (400, 200), color="#38BDF8")
    _arrow(d, (550, 275), (550, 340), color="#EF4444", label="No")
    _arrow(d, (700, 200), (770, 200), color="#10B981", label="Yes")
    _arrow(d, (925, 275), (925, 340), color="#94A3B8", label="Seen")
    _arrow(d, (1080, 200), (1150, 200), color="#10B981", label="New")
    _arrow(d, (1350, 275), (1350, 340), color="#10B981", label="Many / New")
    _arrow(d, (1150, 245), (480, 595), color="#FF4DA6", label="Exclusive Overlap")
    _arrow(d, (480, 625), (550, 625), color="#FF4DA6", label="Change")
    _arrow(d, (480, 685), (550, 815), color="#F59E0B", label="Dispute")
    _arrow(d, (1010, 815), (1080, 740), color="#38BDF8", label="Score")

    img.save(path)


def render_repo_diagram(path: Path) -> None:
    W, H = 1600, 960
    img = Image.new("RGB", (W, H), "#0B0E14")
    d = ImageDraw.Draw(img)
    _header(
        d,
        W,
        "Workflow 2 — Repository Intelligence & Hybrid Retrieval Pipeline",
        "Incremental Git ingestion, multi-language structural extraction, bitemporal snapshots & grounded Q&A",
    )

    # Top row: Ingest pipeline
    _box(d, (40, 125, 330, 360), "1. Git & Preprocess", [
        "• Clone GitHub (--filter=blob:limit) or",
        "  inspect local repo at branch/SHA",
        "• Scrub tokens via redact_secrets()",
        "• Filter .gitignore, binaries, vendor dirs",
        "• Respect max_files & max_file_bytes",
    ], outline="#38BDF8", badge="STAGE 1", badge_bg="#38BDF8")

    _box(d, (370, 125, 690, 360), "2. Incremental SHA Cache", [
        "Compare file SHA-256 against",
        "repo_file_cache:",
        "• Unchanged -> SKIP (0 DB writes!)",
        "• Modified/Deleted -> expire_facts()",
        "  closes valid_to at commit date & clears",
        "  stale ingest_keys + FTS chunks",
    ], outline="#F59E0B", badge="STAGE 2", badge_bg="#F59E0B")

    _box(d, (730, 125, 1140, 360), "3. Parallel Structural Analysis", [
        "ThreadPoolExecutor dispatches parsers:",
        "• Python (stdlib ast): accurate AST + calls",
        "• JS/TS, Go, Java: structural lexical parsers",
        "• docs_config.py: manifests, Docker, CI,",
        "  OpenAPI, env & Markdown (DOCUMENTED_BY)",
        "• Tags EXTRACTED vs INFERRED confidence",
    ], outline="#FF4DA6", badge="STAGE 3", badge_bg="#FF4DA6")

    _box(d, (1180, 125, 1560, 360), "4. Batch Persist & Index", [
        "• record_facts_batch(): single in-memory",
        "  cache load -> multi-thousand chunk TX",
        "• Index semantic snippets into",
        "  code_chunks + FTS5 + vector blobs",
        "• Save repo_snapshots checkpoint",
        "• verify_chain() confirms ledger integrity",
    ], outline="#10B981", badge="STAGE 4", badge_bg="#10B981")

    # Bottom row: Retrieval & Impact
    _box(d, (40, 470, 520, 740), "5. Hybrid Question Answering (ask_repository)", [
        "Runs 3 complementary retrieval signals in SQLite:",
        "  A) Lexicon/Keyword: SQLite FTS5 BM25 on code_chunks_fts",
        "  B) Semantic Similarity: Cosine similarity against 256-dim",
        "     LocalHashEmbeddingProvider (or Gemini embeddings)",
        "  C) Graph Facts: Structured facts matching symbols/terms",
        "Respects time context (current / as_of / as_known) and links",
        "each chunk/fact back to file_path:Lstart-Lend + commit SHA.",
    ], fill="#131926", outline="#38BDF8", badge="HYBRID Q&A", badge_bg="#38BDF8")

    _box(d, (560, 470, 1040, 740), "6. Impact & Commit Diff (repo_query.py)", [
        "Change Impact Analysis (analyze_impact):",
        "  • Resolves target symbol/file seed entities",
        "  • Bounded reverse-BFS over CALLS, IMPORTS, DEPENDS_ON,",
        "    INHERITS, IMPLEMENTS, CONFIGURED_BY, TESTED_BY",
        "  • Ranks affected modules & cites file/line evidence",
        "Commit Comparison (compare_snapshots):",
        "  • Diffs added vs expired facts across any two commits.",
    ], fill="#181322", outline="#FF4DA6", badge="IMPACT + DIFF", badge_bg="#FF4DA6")

    _box(d, (1080, 470, 1560, 740), "7. Grounded Synthesis & Guardrails", [
        "Strict anti-hallucination guarantees:",
        "• Insufficient Evidence Gate: refuses cleanly if no retrieved",
        "  fact or chunk exceeds minimum relevance threshold.",
        "• Offline Deterministic Mode (Default): summarizes",
        "  extracted relationships + evidence URIs locally.",
        "• Optional Gemini Mode (GEMINI_API_KEY): bounded context,",
        "  cached answers, retries/backoff + automatic fallback.",
    ], fill="#10211B", outline="#10B981", badge="ZERO HALLUCINATION", badge_bg="#10B981")

    _box(d, (40, 785, 1560, 915), "Large-Repository Graph Projection (graph.py::project_subgraph)", [
        "Real repos produce 10,000-35,000+ nodes. Rendering every edge in the browser would freeze the DOM, so project_subgraph()",
        "computes focus neighborhoods or highest-degree hubs directly in SQL (max_nodes=180, max_edges=320 default), surfaces a clear",
        "truncation badge ('Showing top X of Y nodes'), and lets users click any node/edge to inspect full provenance & timeline.",
    ], fill="#131620", outline="#64748B")

    _arrow(d, (330, 240), (370, 240), color="#38BDF8")
    _arrow(d, (690, 240), (730, 240), color="#F59E0B")
    _arrow(d, (1140, 240), (1180, 240), color="#FF4DA6")
    _arrow(d, (1370, 360), (800, 470), color="#10B981", label="Indexed Graph & Chunks")
    _arrow(d, (520, 605), (560, 605), color="#38BDF8")
    _arrow(d, (1040, 605), (1080, 605), color="#FF4DA6")

    img.save(path)


def _xml_p(text: str, style: str = "Normal", bold: bool = False, color: str | None = None, size_pt: int | None = None) -> str:
    rpr_parts = ['<w:rFonts w:ascii="Helvetica" w:hAnsi="Helvetica" w:cs="Helvetica"/>']
    if bold:
        rpr_parts.append("<w:b/>")
    if color:
        rpr_parts.append(f'<w:color w:val="{color}"/>')
    if size_pt:
        sz = size_pt * 2
        rpr_parts.append(f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>')
    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>"
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def _xml_bullet(lead: str, body: str) -> str:
    return (
        '<w:p><w:pPr><w:spacing w:before="40" w:after="60"/><w:ind w:left="360"/></w:pPr>'
        '<w:r><w:rPr><w:rFonts w:ascii="Helvetica" w:hAnsi="Helvetica"/><w:b/><w:color w:val="1E293B"/></w:rPr>'
        f'<w:t xml:space="preserve">• {escape(lead)} </w:t></w:r>'
        '<w:r><w:rPr><w:rFonts w:ascii="Helvetica" w:hAnsi="Helvetica"/><w:color w:val="334155"/></w:rPr>'
        f'<w:t xml:space="preserve">{escape(body)}</w:t></w:r></w:p>'
    )


def _xml_table(headers: list[str], rows: list[list[str]]) -> str:
    def _cell(val: str, header: bool = False) -> str:
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="111827"/>' if header else '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/>'
        tc = "FFFFFF" if header else "1E293B"
        b = "<w:b/>" if header else ""
        return (
            f'<w:tc><w:tcPr>{shd}<w:tcMar><w:top w:w="90" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/>'
            '<w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar></w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:before="20" w:after="20"/></w:pPr><w:r><w:rPr>'
            f'<w:rFonts w:ascii="Helvetica" w:hAnsi="Helvetica"/>{b}<w:color w:val="{tc}"/><w:sz w:val="19"/>'
            f'</w:rPr><w:t xml:space="preserve">{escape(str(val))}</w:t></w:r></w:p></w:tc>'
        )

    trs = ["<w:tr>" + "".join(_cell(h, header=True) for h in headers) + "</w:tr>"]
    for row in rows:
        trs.append("<w:tr>" + "".join(_cell(c, header=False) for c in row) + "</w:tr>")
    tbl_pr = (
        '<w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblBorders>'
        '<w:top w:val="single" w:sz="6" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="6" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:color="E2E8F0"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders></w:tblPr>'
    )
    return f"<w:tbl>{tbl_pr}{''.join(trs)}</w:tbl>"


def _xml_image(rid: str, doc_id: int, img_path: Path, caption: str) -> str:
    with Image.open(img_path) as im:
        iw, ih = im.size
    max_w_emu = 5850000  # ~6.4 inches wide (fits 8.5" page with margins)
    cx = max_w_emu
    cy = int(max_w_emu * (ih / max(iw, 1)))
    drawing = (
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="140" w:after="60"/></w:pPr><w:r><w:drawing>'
        '<wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:docPr id="{doc_id}" name="{escape(img_path.name)}"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:nvPicPr><pic:cNvPr id="{doc_id}" name="{escape(img_path.name)}"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )
    cap = _xml_p(caption, style="Normal", bold=False, color="475569", size_pt=9)
    return drawing + cap


def build_docx(benchmarks: list[dict[str, Any]]) -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    img1 = MEDIA_DIR / "arch_flow.png"
    img2 = MEDIA_DIR / "arbitration_flow.png"
    img3 = MEDIA_DIR / "repo_pipeline_flow.png"
    render_arch_diagram(img1)
    render_arbitration_diagram(img2)
    render_repo_diagram(img3)

    body: list[str] = [
        _xml_p("MemoryMesh — Detailed Backend Architecture & Workflow Report", style="Title", bold=True, color="0F172A", size_pt=22),
        _xml_p(
            "Local-first, bitemporal, conflict-aware engineering memory & Phase 1 Repository Intelligence Engine",
            style="Subtitle", bold=False, color="DB2777", size_pt=12,
        ),
        _xml_p("1. Plain-English Overview: Why the Backend Works This Way", style="Heading1", bold=True, color="0F172A", size_pt=15),
        _xml_p(
            "Traditional notes, wikis, and vector stores suffer from silent overwrite amnesia: once a system changes "
            "(for example, backend runtime upgrading from Python 3.10 to Python 3.12, or a repository refactoring a module), "
            "the old fact disappears and competing team claims either get merged carelessly or lost.",
        ),
        _xml_p(
            "MemoryMesh solves this with a single-file SQLite backend built around four simple rules: "
            "(1) Every fact must cite real evidence — claims without a source URI are cleanly rejected; "
            "(2) Every change is appended to a SHA-256 hash-chained event ledger so nothing is silently overwritten; "
            "(3) Two clocks track reality separately (Valid Time = when something was true in the world; Transaction Time = when MemoryMesh learned it); "
            "(4) Genuine disagreements are preserved as open Conflicts and scored transparently rather than guessed away.",
        ),
        _xml_image("rId2", 1, img1, "Figure 1: End-to-End MemoryMesh Backend Architecture & Data Flow."),

        _xml_p("2. Workflow 1: Team Knowledge Claims & Conflict Arbitration", style="Heading1", bold=True, color="0F172A", size_pt=15),
        _xml_p(
            "Whenever a user, rule-based extractor, optional Gemini extractor, or Graphify import submits a CandidateFact "
            "into src/memorymesh/store.py (record_fact), it runs through a deterministic 4-gate pipeline:",
        ),
        _xml_bullet("Evidence Gate:", "Checks that at least one EvidenceIn record has a non-empty source URI. Unsourced claims stop immediately with outcome REJECT and are logged in ingest_results without creating facts."),
        _xml_bullet("Entity Resolution & Idempotency:", "Normalizes entities (exact match, entity_aliases, or conservative >=95% fuzzy match for non-code entities; exact path/symbol lookup for structural code entities). Computes a SHA-256 idempotency_key so exact re-ingestion returns DUPLICATE with zero new facts and zero audit events."),
        _xml_bullet("Predicate Policy (policies.yaml):", "Single-valued exclusive predicates (uses_runtime, uses_cache, uses_database, owned_by, status) check for overlapping active claims. Multi-valued predicates (depends_on, imports, calls, defines, contains) coexist cleanly via COEXIST."),
        _xml_bullet("Supersession vs Conflict:", "Explicit transitions ('migrated to' or change_mode='supersede') mark the prior fact superseded, close its valid_to cleanly, and link supersedes_fact_id. Uncoordinated disagreements mark both claims contested inside a single open conflict and invoke arbitration.py."),
        _xml_bullet("5-Factor Conflict Scoring:", "arbitration.py weights Source Authority (0.35), Recency (0.25), Confidence (0.20), Evidence Corroboration (0.10), and Specificity (0.10) to recommend a winner. Auto-resolution stays disabled by default so an engineer decides in the UI."),
        _xml_image("rId3", 2, img2, "Figure 2: Six Deterministic Ingestion Outcomes & Arbitration Decision Workflow."),

        _xml_p("3. Workflow 2: Repository Intelligence & Hybrid Retrieval (Phase 1)", style="Heading1", bold=True, color="0F172A", size_pt=15),
        _xml_p(
            "Phase 1 extends MemoryMesh from prose notes to large multi-language GitHub and local repositories "
            "(src/memorymesh/repo/ + src/memorymesh/repo_query.py + src/memorymesh/ai.py):",
        ),
        _xml_bullet("Step 1 — Git Connectivity & Preprocessing:", "git_connector.py accepts public URLs without login, optional GITHUB_TOKEN (scrubbed from all logs via redact_secrets), or local folders, fetching branch/SHA metadata and running shallow Windows-safe checkouts. preprocess.py applies .gitignore rules, skips binaries/node_modules/build/lockfiles, detects languages/monorepo packages, and enforces max_files and max_file_bytes caps honestly ('partial' status when capped)."),
        _xml_bullet("Step 2 — Incremental SHA-256 Cache & Commit Expiry:", "repo/ingestor.py compares every selected file's SHA-256 content hash against repo_file_cache. Unchanged files take 0 writes. Modified or deleted files trigger expire_facts(), closing prior facts at the new commit date and cleaning stale ingest_keys/chunks."),
        _xml_bullet("Step 3 — Parallel Multi-Language Analysis:", "ThreadPoolExecutor runs pluggable parsers for Python (stdlib ast), JavaScript/TypeScript, Go, and Java plus docs_config.py (pyproject.toml, package.json, go.mod, Cargo.toml, pom.xml, Dockerfile, Compose, GitHub Actions, OpenAPI, .env, Markdown docs). Code symbols get EXTRACTED confidence; heuristic edges get INFERRED confidence."),
        _xml_bullet("Step 4 — High-Throughput Batched Writes & Search Indexes:", "record_facts_batch() caches project entities/keys/triples once per call in memory, writes structural facts in multi-thousand batches with WAL + synchronous=NORMAL, indexes snippets into SQLite FTS5 (code_chunks_fts) plus 256-dim L2-normalized local hash embeddings (or Gemini embeddings when enabled), and verifies the SHA-256 ledger."),
        _xml_bullet("Step 5 — Hybrid Q&A, Change Impact & Subgraph Projection:", "ask_repository() combines FTS5 BM25 + cosine vector similarity + graph traversal and refuses cleanly when evidence is insufficient. analyze_impact() walks reverse dependency/call edges up to depth N. graph.py::project_subgraph() selects bounded hub/focus subgraphs in SQL so large repositories stay fast in the browser."),
        _xml_image("rId4", 3, img3, "Figure 3: Repository Intelligence Incremental Ingestion & Hybrid Search Workflow."),

        _xml_p("4. Backend Module Reference", style="Heading1", bold=True, color="0F172A", size_pt=15),
        _xml_table(
            ["Module / File", "Layer", "Primary Responsibility"],
            [
                ["src/memorymesh/db.py + migrations/", "Storage", "SQLite WAL connections, schema v1 + v2 tables, predicate sync"],
                ["src/memorymesh/events.py", "Ledger", "Append-only SHA-256 hash-chained audit trail & verify_chain()"],
                ["src/memorymesh/store.py", "Write Path", "record_fact(), record_facts_batch(), expire_facts(), idempotency"],
                ["src/memorymesh/arbitration.py + policy.py", "Arbitration", "5-factor conflict scoring, policies.yaml enforcement, human resolution"],
                ["src/memorymesh/query.py", "Time Travel", "Current, as_of valid-time, as_known transaction-time, provenance"],
                ["src/memorymesh/graph.py + export.py + graphify.py", "Graph", "NetworkX + Cytoscape JSON, lazy project_subgraph, Graphify round-trip"],
                ["src/memorymesh/extract.py", "NL Extract", "Conservative rule-based claim extractor + optional Gemini fallback"],
                ["src/memorymesh/repo/git_connector.py", "Repo Sync", "GitHub metadata/ls-remote, shallow clone, branch/SHA diff, token redaction"],
                ["src/memorymesh/repo/preprocess.py", "Preprocess", ".gitignore, binary/vendor filters, monorepo & max_files guardrails"],
                ["src/memorymesh/repo/parsers/ + docs_config.py", "Analyzers", "Python AST, JS/TS, Go, Java, manifests, Docker/CI/OpenAPI, Markdown"],
                ["src/memorymesh/repo/ingestor.py", "Pipeline", "Incremental SHA cache, parallel parse, FTS5 + vector indexing"],
                ["src/memorymesh/ai.py + repo_query.py", "Intelligence", "Local/Gemini embeddings, hybrid Q&A, BFS impact, snapshot comparison"],
            ],
        ),

        _xml_p("5. Verified 5-Repository Benchmark & Test Results", style="Heading1", bold=True, color="0F172A", size_pt=15),
        _xml_p(
            "Automated verification covers 49 pytest tests across schema migrations, batched writes, multi-language parsers, "
            "bitemporal divergence, conflict resolution, Graphify interop, Streamlit AppTest UI pages, and SHA-256 chain integrity, "
            "plus benchmarks across five major open-source GitHub repositories (capped honestly at max_files=1,000 per repo).",
        ),
    ]

    if benchmarks:
        rows = []
        for b in benchmarks:
            rows.append([
                b.get("repo", ""),
                f"{b.get('status', '')} ({b.get('files_processed', 0)}/{b.get('files_discovered', 0)})",
                f"{b.get('symbols_extracted', 0):,}",
                f"{b.get('nodes_total', 0):,} / {b.get('edges_active', 0):,}",
                f"{b.get('duration_sec', 0)}s / {b.get('peak_mem_mb', 0)}MB",
                f"{b.get('provenance_coverage_pct', 0)}% ({'OK' if b.get('chain_verified') else 'ERR'})",
            ])
        body.append(
            _xml_table(
                ["Repository", "Scope (Proc/Disc)", "Symbols", "Nodes / Active Edges", "Time / Peak RAM", "Provenance / Chain"],
                rows,
            )
        )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        f'<w:body>{"".join(body)}'
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080"/></w:sectPr>'
        '</w:body></w:document>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '</Types>'
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/arch_flow.png"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/arbitration_flow.png"/>'
        '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/repo_pipeline_flow.png"/>'
        '</Relationships>'
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Helvetica" w:hAnsi="Helvetica" w:cs="Helvetica"/>'
        '<w:sz w:val="21"/><w:color w:val="1E293B"/>'
        '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="110" w:line="260" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:pPr><w:spacing w:before="60" w:after="80"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:pPr><w:spacing w:before="0" w:after="200"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="Heading 1"/><w:pPr><w:keepNext/><w:spacing w:before="220" w:after="90"/></w:pPr></w:style>'
        '</w:styles>'
    )

    with zipfile.ZipFile(OUT_DOCX, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/document.xml", document_xml)
        zf.write(img1, "word/media/arch_flow.png")
        zf.write(img2, "word/media/arbitration_flow.png")
        zf.write(img3, "word/media/repo_pipeline_flow.png")


def main() -> int:
    benchmarks: list[dict[str, Any]] = []
    if BENCH_JSON.exists():
        benchmarks = json.loads(BENCH_JSON.read_text(encoding="utf-8"))
    build_docx(benchmarks)
    print(f"Generated {OUT_DOCX} ({OUT_DOCX.stat().st_size:,} bytes) + PNG diagrams in {MEDIA_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
