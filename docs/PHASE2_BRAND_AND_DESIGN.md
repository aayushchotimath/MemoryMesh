# MemoryMesh Phase 2 — Brand & Design Audit, System and Voice

This document is the working brief for the Phase 2 redesign. It records what was
wrong, what we decided, and the rules every screen follows. It is applied in
`web/` (React + TypeScript) and `src/memorymesh/api.py`.

Inputs read before deciding: `UID/flourish.studio-DESIGN.md`, the five Flourish
reference screenshots (hero, template gallery, "Team up, stay on brand", sankey,
treemap), `Artefacts/MEMORYMESH_BACKEND_REPORT.md`, `Artefacts/Flow.pdf`,
`README.md`, `ANTIGRAVITY_HANDOVER.md`, `ARCHITECTURE.md`, `app.py`, and the
backend in `src/memorymesh/`. Skills applied: Taste (`design-taste-frontend`
2.5.1 and `high-end-visual-design`) and Marketing `brand-review`.

---

## 1. Audit — what the Phase 1 UI got wrong

### Brand and copy (brand-review, generic review mode — no prior guide existed)

| Finding | Severity | Example | Fix |
|---|---|---|---|
| The product never says what problem it solves. Every page opens on mechanism. | High | "Ingest GitHub or local repositories incrementally, explore structural code/doc graphs, analyze blast-radius impact…" | Lead with the reader's problem, then the mechanism. |
| Internal vocabulary leaks into headings. | High | "AST + FTS5 + Bitemporal", "Lazy Subgraph Explorer & Provenance" | Name the job ("Explore the code"), put mechanisms in help text. |
| Inconsistent names for the same thing. | Medium | "Current belief" / "active beliefs" / "Current knowledge" / "current facts" | One term per concept (see Terminology). |
| Title Case headings mixed with sentence case. | Medium | "Commit Comparison & History" vs "Current belief" | Sentence case everywhere. |
| Buttons without objects. | Medium | "Analyze impact", "Compare snapshots" | Verb + object: "Trace the impact", "Compare these commits". |
| Unqualified claims. | Low | "never fabricates an answer" | Keep as a design promise backed by the refusal path; phrase as behaviour ("says so when it can't find evidence"). |

### Visual (Taste checklist)

- Generic dark dashboard: hot-pink accent on near-black, glowing pill badges on
  every row, eight equal metric cards — reads as a template.
- No hierarchy between a page title, a section and a card; everything is a box.
- Pills used for every label, not only for filters.
- Graph rendered in an iframe with its own font and colours.
- Streamlit layout limits: no real routing, no responsive control, every
  interaction reruns the page.

---

## 2. Brand positioning

**Name:** MemoryMesh
**Line:** *Understand any codebase. Remember why it works.*
**Supporting copy:** MemoryMesh turns a repository into a living knowledge
graph: code, architecture, decisions and changes, each tied to the date it
became true and the file that proves it.

The underlying product truth (from the backend): every statement has a source,
two time axes, and a status; disagreements are kept and shown, never silently
overwritten.

**Why search isn't enough (the homepage's second beat):** search finds lines
that match words. It can't tell you what calls a function, what was true last
month, or which of two documents is right.

### Messaging pillars (in priority order)

1. **Understand** — map any repository into modules, symbols and the links between them.
2. **Remember** — every fact keeps the day it became true and the day MemoryMesh learned it.
3. **Prove** — every answer cites a file and line range. No source, no answer.
4. **Disagree in the open** — conflicting claims stay visible, scored and explained, until a person decides.

### Personality

A senior engineer who has been on the team for years and kept good notes. Answers
plainly, shows the receipts, and says "I don't know" when that's the truth.

### Voice attributes

**Plainspoken**
- We are: short sentences, everyday words, the specific noun.
- We are not: casual or jokey.
- Sounds like: "Paste a GitHub link. We'll map it in a few minutes."
- Not like: "Seamlessly leverage AI to unlock your codebase."

**Precise**
- We are: exact counts, dates and file paths.
- We are not: dense jargon in headings.
- Sounds like: "Changed in ADR-012 on 12 Oct. Recorded here on 13 Oct."
- Not like: "Bitemporal FTS5 hybrid retrieval engine."

**Calm**
- We are: confident, measured, no exclamation marks.
- We are not: hype.
- Sounds like: "Two sources disagree. Both are kept until you choose."
- Not like: "Revolutionise how your team handles conflicts!"

**Honest**
- We are: upfront about limits.
- We are not: apologetic or vague.
- Sounds like: "Not enough evidence to answer. Try naming a file or symbol."
- Not like: "Oops! Something went wrong."

### Tone by context

| Context | Tone |
|---|---|
| Homepage | Confident, benefit first, one idea per section |
| Empty states | Helpful, one next step |
| Errors | Blame-free, what happened + what to try |
| Conflict review | Neutral, factual, both sides shown equally |
| Ask answers | Direct, cited, refuses without evidence |

### Style rules

- Sentence case for every heading, tab and button.
- Buttons are a verb and an object ("Map this repository", "Keep this claim").
- Oxford comma: no (matches the supporting line). Contractions: yes.
- Numerals for all numbers. Dates as `12 Oct 2026` in prose, ISO in data tables.
- No exclamation marks, no ellipses in UI copy, no emoji.
- Mechanisms (FTS5, BM25, SHA-256) appear only in help text and the "How it works" section.

### Terminology

| Use | Avoid |
|---|---|
| fact | belief (in UI), triple |
| claim (an incoming statement before it's a fact) | candidate |
| source | evidence URI |
| current | active belief, current knowledge |
| history / superseded | archived |
| conflict | dispute, contradiction (except in marketing body copy) |
| snapshot (one ingested commit) | checkpoint |
| valid time — "true in the world" | world time |
| recorded time — "known to MemoryMesh" | transaction time (only in help text) |

Banned phrases: unlock, revolutionise, seamless(ly), leverage, next-generation,
AI-powered, empower, supercharge, game-changing, cutting-edge, insights (as a noun).

---

## 3. Design system

### Direction

Taken from Flourish Light: a bright, editorial canvas; black ink; one confident
blue; a second accent used only to pair with the blue; thin borders over
shadows; small radii; a black product frame around the working app.

Adapted for a developer tool: higher information density inside the app,
monospace for paths and hashes, and colour that always carries meaning.

### Where we deliberately departed from a skill

| Rule | Source | Decision |
|---|---|---|
| "Banned fonts: Helvetica, Arial" | high-end-visual-design | Overridden by the brief: Helvetica with Arial and sans-serif fallbacks. The local `helvetica-255` files are served by the API. |
| Pills, `rounded-[2rem]` double bezels, `py-24`–`py-40` sections | high-end-visual-design | Overridden by the brief (no excess pills, radii or empty space). Radii stay at 3px / 6px / 8px. Marketing sections use generous but bounded padding; app screens are dense. |
| "Never violet" | design-taste-frontend | Kept one violet, used only as the semantic colour for **recorded time** (the transaction axis), pairing with blue for **valid time**. This mirrors the Flourish hero's two-highlight device and gives the two time axes a consistent visual language. Never used for decoration, gradients or grounds. |

### Tokens

| Token | Value | Use |
|---|---|---|
| `--ink` | `#0A0A0A` | Text, black frame, primary borders |
| `--ink-2` | `#3D3D3D` | Secondary text |
| `--ink-3` | `#6B6B6B` | Tertiary text, captions |
| `--paper` | `#FFFFFF` | Canvas, cards |
| `--paper-2` | `#F6F6F4` | Inset panels, code background |
| `--line` | `#E5E7EB` | Hairlines |
| `--line-2` | `#D1D5DB` | Input borders |
| `--blue` | `#1364E2` | Primary action, links, current facts, valid time |
| `--blue-tint` | `#D6E0F5` | Highlight block, selected rows |
| `--violet` | `#8A56E8` | Recorded time only |
| `--violet-tint` | `#E6D7FA` | Recorded-time highlight |
| `--amber` | `#B54708` / tint `#FEF0C7` | Contested facts, open conflicts |
| `--red` | `#D92D20` / tint `#FEE4E2` | Errors, rejected claims |
| `--green` | `#067647` / tint `#DCFAE6` | Verified chain, resolved |
| `--grey` | `#8A8A8A` | Superseded / historical |

Status language (used in every table, chip and graph edge):

| Status | Colour | Graph edge |
|---|---|---|
| current (asserted, confirmed) | blue | solid |
| contested | amber | dashed |
| superseded / historical | grey | dotted |
| retracted / rejected | red | dotted, faded |

### Type

`Helvetica, "Helvetica Neue", Arial, sans-serif`. Monospace: `"SF Mono", Menlo, Consolas, monospace`.

| Style | Size / line | Weight | Tracking |
|---|---|---|---|
| Display (homepage h1) | 64 / 72 (40 / 46 on phone) | 400 | -0.02em |
| H1 (screen title) | 28 / 34 | 400 | -0.01em |
| H2 | 20 / 26 | 700 | 0 |
| Body | 15 / 22 | 400 | 0 |
| Small | 13 / 18 | 400 | 0 |
| Label | 12 / 16 | 700 | 0.02em |
| Mono | 12.5 / 18 | 400 | 0 |

Hierarchy comes from size and weight, never from colour alone.

### Space, radius, depth

- Spacing scale: 4, 8, 12, 16, 20, 28, 38, 56, 76.
- Radius: 3px buttons and inputs, 6px chips, 8px cards and frames. Nothing rounder.
- Depth: 1px hairlines. One shadow token, for popovers only.

### Components

- **Buttons** — primary (blue fill), secondary (black 1px border), quiet (text). 40px tall in app, 52px on homepage. Press scales to 0.98.
- **Status mark** — a 7px square + label, not a pill. Pills are reserved for filter chips.
- **Fact row** — subject · predicate · object, status mark, two time stamps (valid in blue, recorded in violet), source path in mono.
- **Panel** — white, 1px line, 8px radius, header row with title and one action.
- **Source reference** — mono path with `:L12–L40`, opens the source viewer.
- **Black frame** — the app shell header, matching the Flourish product frame.

### Motion

- One curve: `cubic-bezier(0.32, 0.72, 0, 1)`, 180–320ms.
- Only transform and opacity animate.
- The hero enters once. No scroll-triggered fades on app screens.
- `prefers-reduced-motion` removes all motion.

### Iconography

One inline SVG set, 16px, 1.5px stroke, round caps, drawn for this product
(repository, graph, ask, clock, conflict, file, folder, search, arrow). No icon
font.

---

## 4. Information architecture

| Route | Screen | Job |
|---|---|---|
| `/` | Homepage | Explain the product; connect a repository; live graph demo |
| `/app` | Overview | What's in this workspace and what needs attention |
| `/app/ingest` | Add | Map a repository; add a claim; extract claims from text; import Graphify |
| `/app/explore` | Explorer | Browse files, languages, key modules, read source |
| `/app/graph` | Graph | Explore relationships in time, with sources |
| `/app/ask` | Ask | Cited answers, change impact, commit comparison |
| `/app/memory` | Memory | Timeline, two time axes, history, sources, audit log |
| `/app/conflicts` | Conflicts | Review competing claims and decide |
