# Graphify Repository Report

**Purpose:** Establish, from direct source inspection, what the Graphify repository actually does, what its data model and runtime look like, and which parts are relevant to **MemoryMesh** — a temporal, conflict-aware engineering knowledge memory system.

**Analysis date:** 2026-12-05
**Repository:** `https://github.com/Graphify-Labs/graphify`
**Inspected commit:** `32836e2b92d7e5e65f709f6d920e4c13af5e59f6` (2026-12-03, release 0.9.126)
**Inspection copy:** `C:\Users\Aayush\AppData\Local\Temp\opencode\graphify` (read-only clone; the original repository was not modified)
**Package:** `graphifyy` 0.9.126
**License:** Apache-2.0; portions previously contributed under MIT remain available under MIT (`LICENSE-MIT`)
**Copyright:** Safi Shamsi and the Graphify contributors

---

## 1. Executive summary

Graphify is a **local-first code-and-document knowledge graph builder** packaged as a Python library plus an AI-assistant "skill". It parses a folder of source code, docs, papers, images, audio, and video; constructs a NetworkX graph of entities and relationships; clusters it into communities; produces a Markdown report; and serves the graph to coding agents through an MCP server.

The most important findings for MemoryMesh are:

1. **Graphify is a graph builder and retriever, not a memory system with temporal truth maintenance.** Its persisted `graph.json` describes the *current* extracted structure. There are no `valid_from` / `valid_to` / `recorded_at` / `superseded_at` fields and no bitemporal query path.
2. **Conflict handling is limited to one derived artifact.** `reflect.py` buckets work-memory signals into `preferred` / `tentative` / `contested` / `dead_ends` / `corrections`, but "contested" means *mixed query outcome signals* (some useful, some dead-end), not *two contradictory facts about the same subject*. The graph core has no contradiction detector or arbitration engine.
3. **The graph format is clean and reusable.** `graph.json` is NetworkX node-link JSON with `schema_version = 1`, stable node IDs, explicit provenance fields, confidence tiers, and an `also_seen` list that preserves repeated evidence for the same edge. This is an excellent substrate for a MemoryMesh projection and export format.
4. **Several small modules are directly reusable under Apache-2.0**, especially canonical ID normalization (`ids.py`), the extraction validator (`validate.py`), the confidence model, the edge-evidence folding pattern in `build.py`, and the MCP server shape in `serve.py`.
5. **The work-memory subsystem (`reflect.py` + `ingest.save_query_result`) is the closest existing analog to MemoryMesh**, but it is experiential and non-temporal. It aggregates Q&A outcomes with a 30-day half-life and writes `LESSONS.md` plus a `.graphify_learning.json` sidecar; it never mutates `graph.json`. MemoryMesh should borrow its decay, corroboration, and provenance-cap ideas, not its storage model.
6. **The largest gap — and therefore the core opportunity — is fact-level bitemporality plus conflict arbitration.** Graphify records *what is connected to what now*. MemoryMesh must record *what was believed to be true, when it was true, when it was recorded, why, and what contradicted it*.

**Reuse verdict:** reuse Graphify's **patterns and small utilities** (IDs, validation, confidence, evidence folding, MCP interface shape, graph serialization) rather than forking the pipeline. Build MemoryMesh as a separate system of record with a Graphify `graph.json` **adapter** and a temporal graph **projection**.

---

## 2. What Graphify is

Graphify combines two delivery forms:

- **A Python library** (`graphify/`) that performs detection, extraction, graph assembly, clustering, analysis, reporting, and export.
- **An assistant skill** (`skills/`, plugin manifests for Claude Code, Codex, OpenCode, Gemini CLI, Cursor, and others) that orchestrates the library from an AI coding agent.

Its stated purpose in `pyproject.toml` is to "turn any folder of code, docs, papers, images, or videos into a queryable knowledge graph." The output is a `graphify-out/` directory containing `graph.json`, a human-readable `GRAPH_REPORT.md`, optional visualizations, and derived artifacts.

The system is **local-first for code**: Pass 1 uses Tree-sitter and local parsers with no API calls. LLM usage is reserved for documents, papers, images, and transcripts (Pass 3), and even there the default mode dispatches the host assistant's own subagents rather than requiring a separate API key.

### 2.1 Verified pipeline

`ARCHITECTURE.md` states the canonical pipeline:

```
detect() → extract() → build() → cluster() → analyze helpers → report.generate() → export.to_*()
```

The documentation describes three extraction passes:

| Pass | Input | Technology | Cost |
|---|---|---|---|
| Pass 1 — Code structure | Source code | Tree-sitter (33 grammars) + 8 built-in parsers; SQL and Shopify/Liquid special handling | Free, local |
| Pass 2 — Video/audio | Media files | `faster-whisper` transcription, cached | Local compute |
| Pass 3 — Docs/papers/images | Markdown, PDF, images, transcripts | LLM subagents or `graphify extract --backend` (Gemini, Kimi, OpenAI, DeepSeek, Ollama) | Tokens |

After extraction, `build()` assembles a NetworkX graph, `cluster()` assigns communities, `analyze.py` computes god nodes / surprising connections / import cycles / graph diffs, `report.generate()` writes the Markdown report, and `export.py` serializes to JSON, HTML, SVG, GraphML, Obsidian, Canvas, or Cypher.

### 2.2 Module map (verified entry points)

| Module | Entry point(s) | Responsibility |
|---|---|---|
| `detect.py` | `detect(root)` | Scan directory, classify files, count words, produce scan summary |
| `extract.py` | `extract(paths, root=...)`, `collect_files(target)` | AST + semantic extraction into `{nodes, edges, hyperedges}` |
| `build.py` | `build(extractions)`, `build_from_json(extraction)`, `build_merge(...)` | Assemble/reconcile NetworkX graph, IDs, dedup, provenance folding |
| `cluster.py` | `cluster(G)` | Leiden (graspologic) with Louvain fallback; cohesion scores; hub exclusion |
| `analyze.py` | `god_nodes`, `surprising_connections`, `suggest_questions`, `find_import_cycles`, `graph_diff` | Structural analysis |
| `affected.py` | reverse traversal | Blast-radius / affected-node analysis |
| `report.py` | `generate(...)` | `GRAPH_REPORT.md` |
| `export.py` | `to_json`, `to_html`, `to_obsidian`, `to_svg`, `to_graphml`, `to_canvas`, `to_cypher` | Serialization |
| `serve.py` | `serve(graph_path)`, `serve_http(...)` | MCP stdio/HTTP server |
| `validate.py` | `validate_extraction(data)`, `assert_valid(data)` | Extraction schema validation |
| `ids.py` | `normalize_id`, `make_id`, `decl_salt`, `DeclIdRegistry` | Canonical node-ID normalization |
| `dedup.py` | `deduplicate_entities(...)` | Fuzzy entity merge (Jaro-Winkler, MinHash, union-find) |
| `cache.py` | semantic/AST cache | SHA-256 content-addressed incremental extraction |
| `reflect.py` | reflection pipeline | Work-memory lessons from Q&A outcomes |
| `ingest.py` | `ingest(url, ...)`, `save_query_result(...)` | URL capture + work-memory record writer |
| `security.py` | URL/path/label validation, safe fetch | Input hardening |

Source: `ARCHITECTURE.md:22-39`; module presence verified in `graphify/`.

---

## 3. Data model

### 3.1 Graph container

`graph.json` uses NetworkX's **node-link** format (`json_graph.node_link_data(G, edges="links")`) and carries:

- `directed` (Graphify builds an undirected `nx.Graph` by default; it preserves true edge direction separately in `_src` / `_tgt`)
- `multigraph`
- `graph` metadata: `schema_version` (currently `1`), `graphify_version`, `hyperedges`
- `nodes`
- `links`
- optional `built_at_commit`

`GRAPH_SCHEMA_VERSION = 1` is defined in `graphify/export.py:202`. The graph metadata is stamped at write time (`export.py:619-632`). Note that the **AST cache schema** is versioned separately and is much higher (the 0.9.126 release commit references cache schema 62); it is not the graph output schema.

### 3.2 Node schema

Verified required fields (`validate.py:4-6`) and emitted fields (`export.py`, `build.py`):

| Field | Type | Notes |
|---|---|---|
| `id` | string | Canonical, normalized identifier (see §4) |
| `label` | string | Human-readable name |
| `file_type` | enum | `code`, `document`, `paper`, `image`, `rationale`, `concept` |
| `source_file` | string | Repo-relative path |
| `source_location` | string | Line/range or heading location |
| `community` | integer | Assigned by clustering at export time |
| `community_name` | string | Optional human label |
| `norm_label` | string | Diacritic-stripped lowercase label, added at export |

`build.py` passes through additional extractor-supplied attributes (e.g., language-specific metadata) without a closed schema.

### 3.3 Edge schema

Verified required fields (`validate.py:7`) and emitted fields:

| Field | Type | Notes |
|---|---|---|
| `source`, `target` | string | Node IDs |
| `relation` | string | Verb phrase, e.g. `calls`, `imports`, `imports_from`, `inherits`, `uses`, `method`, `contains`, `rationale_for`, `semantically_similar_to` |
| `confidence` | enum | `EXTRACTED`, `INFERRED`, `AMBIGUOUS` |
| `confidence_score` | float | Present for `INFERRED`; discrete rubric 0.95/0.85/0.75/0.65/0.55 |
| `source_file` | string | Where the relationship was found |
| `source_location` | string | Line/range |
| `weight` | float | Coerced to a finite non-negative float; default `1.0` |
| `also_seen` | list | Repeated evidence copies for the same relation between the same pair, weakest first |
| `context` | string | Optional extraction context |
| `_src`, `_tgt` | string | True direction preserved through undirected storage |

Fallback confidence scores when a score is missing: `EXTRACTED=1.0`, `INFERRED=0.55`, `AMBIGUOUS=0.2` (`export.py:223`). The documentation explicitly forbids defaulting `INFERRED` to `0.5`; `0.55` is the weakest allowed value.

### 3.4 Hyperedges

Group relationships connecting 3+ nodes live in `G.graph["hyperedges"]`, not in the `links` list (`export.py:226-240`, `614-618`). Each hyperedge is a dict with an `id` and member list, persisted to top-level `hyperedges` in `graph.json`.

### 3.5 What is *not* in the schema

Direct inspection found **no** fields or code paths for:

- `valid_from` / `valid_to` (world validity)
- `recorded_at` / `superseded_at` (transaction/belief time)
- `status` lifecycle (`asserted`, `contested`, `superseded`, `retracted`)
- `supersedes` / `superseded_by` fact lineage
- semantic contradiction detection or fact-level arbitration
- per-fact evidence chains beyond the flat `also_seen` list

This is the central schema gap that MemoryMesh must fill.

---

## 4. Identity, deduplication, and merge behavior

### 4.1 Canonical IDs

`ids.normalize_id` is the single source of truth for node-ID normalization (`ids.py:1-114`). The recipe:

1. Iterate `casefold` → `NFKC` to a fixpoint (handles `İ`, combining marks, Greek ypogegrammeni).
2. Replace runs of non-word characters with `_` (Unicode-aware, so CJK/Cyrillic/Arabic survive).
3. Collapse repeated underscores.
4. Strip leading/trailing underscores.

`make_id(*parts)` joins parts with `_` after stripping `_`/`.` edges, then normalizes. `DeclIdRegistry` disambiguates colliding declarations with a stable 12-hex SHA-1 salt (`decl_salt`). This is directly reusable for MemoryMesh entity keys, with attribution.

### 4.2 Entity deduplication

`dedup.py` performs fuzzy entity resolution using:

- RapidFuzz `JaroWinkler`, `Jaro`, and `DamerauLevenshtein`
- MinHash shingles for near-duplicate text
- union-find for transitive merges
- same-community boost
- guards against short-label false positives, numeric-token differences, content-token swaps, and cross-file file-anchored merges

This is a mature, well-tested pattern for MemoryMesh's entity-resolution layer. It is Apache-2.0 and can be adapted with attribution. For a hackathon, a smaller exact-then-fuzzy implementation may be enough, but the guard logic is worth copying.

### 4.3 Merge and provenance folding

`build.py` reconciles multiple extraction fragments into one graph. Two behaviors matter for MemoryMesh:

1. **`also_seen` folding.** When the same relation between the same two nodes is found more than once, the highest-confidence copy wins and each other copy's `confidence`, `confidence_score`, `source_file`, and `source_location` are appended to `also_seen`, sorted weakest first (`build.py:267-337`, `docs/how-it-works.md:100`). This is a lightweight, proven provenance pattern.
2. **Incremental replacement.** `build_merge` replaces a re-extracted source's prior node/edge contribution per tier while preserving semantic records. The SHA-256 cache (`cache.py`) skips unchanged files. This is a useful model for MemoryMesh's ingestion idempotency, though MemoryMesh must **append** history rather than replace it.

---

## 5. Retrieval and MCP surface

`serve.py` exposes a Model Context Protocol server over stdio or HTTP. Verified tools (`serve.py:3393-3595`):

| Tool | Purpose |
|---|---|
| `query_graph` | BFS/DFS search with `question`, `mode`, `depth` (1–6), `token_budget`, `context_filter`, `demote_docs`, `seeds` |
| `affected` | Reverse traversal: callers/importers impacted by a change |
| `get_node` | Full node details by label or ID |
| `get_section` | Return a Markdown section/page text from the source file |
| `get_neighbors` | Direct neighbors with edge details |
| `get_community` | All nodes in a community |
| `god_nodes` | Most connected nodes |
| `graph_stats` | Node/edge/community/confidence summary |
| `shortest_path` | Shortest path; reports the weakest hop's confidence |
| `import_cycles` | Circular import detection |
| `list_prs` | Open PRs with CI, review, and graph impact |
| `get_pr_impact` | Per-PR graph blast radius |
| `triage_prs` | Actionable PRs with impact data |

Every tool accepts an optional `project_path` for multi-project use (`serve.py:3596-3613`).

### 5.1 Query ranking

The query path is more sophisticated than plain BFS:

- Tokenization, diacritic stripping, Chinese segmentation, and trigram candidate indexing
- IDF-weighted scoring (`_compute_idf`, `_score_nodes`, `_score_query`)
- Seed selection with a score gap ratio (`_pick_seeds`, `gap_ratio=0.2`)
- Relational-intent term handling (e.g., "who calls X")
- Multi-seed BFS/DFS with induced-edge completion
- Token-budgeted text rendering (`_subgraph_to_text`)

MemoryMesh should borrow the **shape** of this retrieval pipeline — lexical scoring, seed selection, graph expansion, budgeted rendering — but add temporal and epistemic filters that Graphify does not have.

---

## 6. Analysis and clustering

- **Clustering:** Leiden via `graspologic` when available, with a Louvain fallback implemented by `networkx` or the bundled `_louvain.py`. Returns `{community_id: [node_ids]}` plus cohesion scores; supports hub exclusion and partition caching. Graphify deliberately avoids embeddings: semantic-similarity edges already shape the graph.
- **God nodes:** high-degree / high-centrality nodes (`analyze.god_nodes`).
- **Surprising connections:** cross-community or unexpected edges (`analyze.surprising_connections`).
- **Graph diff:** node/edge additions and removals between two graphs (`analyze.graph_diff`).
- **Affected:** reverse traversal for blast radius (`affected.py`).
- **Import cycles:** file-level cycle detection.

These are useful for MemoryMesh reports and for detecting when a new fact changes graph topology, but none of them reason about truth or time.

---

## 7. Work memory (`reflect.py`) — the closest existing analog

Graphify has a lightweight **experiential memory** layer:

- Q&A results are saved as Markdown memory docs with frontmatter (`type`, `date`, `question`, `outcome`, `correction`, `contributor`).
- `OUTCOMES = ("useful", "dead_end", "corrected")` (`ingest.py:319`).
- `reflect.py` aggregates signals per node with a **time-decayed signed score** (`_DEFAULT_HALF_LIFE_DAYS = 30.0`).
- Buckets: **preferred** (corroborated useful), **tentative** (one useful signal), **contested** (both positive and negative signals; recency decides), **dead ends**, **corrections**.
- Writes `graphify-out/reflections/LESSONS.md` and a derived `.graphify_learning.json` sidecar (schema version 1, `_PROVENANCE_CAP = 5` most-recent provenance entries per node).
- **Never mutates `graph.json`.** The structural graph remains the durable truth; learning is an overlay.

This is the right *instinct* — separate durable structural truth from derived learning — but it is not temporal fact memory:

| Work memory | MemoryMesh |
|---|---|
| Signals about whether a query was useful | Assertions about what is true |
| Node-level aggregation | Fact-level bitemporal records |
| `contested` = mixed outcomes | `contested` = contradictory assertions |
| Half-life decay of usefulness | Validity intervals + transaction history |
| `LESSONS.md` prose | Queryable facts with provenance chains |
| Never mutates graph | Event-sourced ledger is the system of record |

MemoryMesh should reuse the **decay, corroboration, provenance-cap, and overlay separation** ideas while replacing the storage and semantics.

---

## 8. Export formats

`export.py` and `exporters/` implement:

- `graph.json` — node-link JSON, stable key ordering, atomic write, shrink guard
- `graph.html` — interactive HTML (standard and large variants)
- `graph.svg` — static SVG
- `graph.graphml` — GraphML
- Obsidian vault — one note per node, community overview notes, frontmatter, wikilinks, ownership manifest
- Canvas — Obsidian Canvas
- Neo4j/FalkorDB Cypher — escaped, replayable import script
- Wiki — one Markdown article per community plus index
- `GRAPH_REPORT.md` — human report

The JSON writer is notably robust: atomic replace, canonical key order, non-finite float sanitization, dangling-edge pruning, and a **shrink guard** that refuses to overwrite an existing graph with a smaller one unless forced (`export.py:386-639`). MemoryMesh's export path should copy these safety properties.

---

## 9. Validation, security, and robustness

- `validate.py` enforces required node/edge fields, enum values, string IDs, and endpoint existence. Errors are collected, not fail-fast.
- `security.py` provides URL validation, safe fetching, graph path validation, label sanitization, and graph file size caps.
- `export.py` escapes Cypher identifiers and literals, strips XML-illegal characters, sanitizes YAML scalars, caps filenames by UTF-8 bytes, and handles Windows path limits.
- `build.py` drops malformed edges, coerces non-finite numeric fields, prevents cross-language phantom edges, and fails closed when an edge has no relation.
- The graph writer refuses silent shrink; the backup path snapshots protected artifacts before overwrite.

**Prompt-injection relevance:** Graphify ingests repository content, docs, and media transcripts. Its outputs (labels, summaries, excerpts) are untrusted data. MemoryMesh must make this explicit: never execute instructions found in ingested content, never let an extracted string alter tool behavior, and always retain provenance so a suspect fact can be traced and retracted.

---

## 10. Licensing

| Item | Finding |
|---|---|
| Primary license | Apache License 2.0 (`LICENSE`) |
| Legacy license | MIT for portions contributed before relicensing (`LICENSE-MIT`) |
| NOTICE | Required attribution: "Graphify. Copyright 2026 Safi Shamsi and the Graphify contributors." |
| `pyproject.toml` | `license = "Apache-2.0"`, `license-files = ["LICENSE", "LICENSE-MIT", "NOTICE"]` |
| Trademark | Apache-2.0 does not grant trademark rights; do not brand MemoryMesh as Graphify |

**Obligations if MemoryMesh copies or adapts Graphify code:**

1. Include a copy of the Apache-2.0 license.
2. Preserve the NOTICE file and copyright attribution.
3. State prominently that MemoryMesh is modified/derived where applicable.
4. Retain any MIT notices for files that originated under MIT.
5. Do not imply endorsement by Graphify Labs.

For a hackathon, the practical minimum is a `THIRD_PARTY_NOTICES.md` with the Graphify NOTICE text, the Apache-2.0 license, and a short "Derived from / inspired by" statement. If MemoryMesh only reimplements *ideas* and does not copy code, the license does not obligate derivation notices, but attribution is still the ethical and professional choice.

---

## 11. Gap analysis: Graphify vs. MemoryMesh

| Capability | Graphify today (verified) | MemoryMesh requirement |
|---|---|---|
| Entity/relationship graph | Yes, NetworkX + node-link JSON | Yes — reuse format |
| Stable canonical IDs | Yes (`ids.py`) | Yes — reuse recipe |
| Multi-source provenance per edge | Partial (`also_seen`, `source_file`, `source_location`) | Full evidence records per fact, with hashes and actors |
| Confidence | 3 tiers + score | Keep, add source authority and corroboration |
| Temporal validity | **No** | `valid_from` / `valid_to` per fact |
| Transaction/belief time | **No** | `recorded_at` / `superseded_at` (bitemporal) |
| History preservation | Incremental replacement; no fact history | Append-only event log; never delete |
| Contradiction detection | **No** (only outcome-level "contested") | Predicate-aware conflict detection |
| Arbitration | **No** | Deterministic policy engine + optional LLM/human |
| Fact lifecycle | **No** | asserted / confirmed / contested / superseded / retracted / expired |
| As-of queries | **No** | Valid-time and transaction-time queries |
| Why/explain a belief | Partial node/edge explanation | Evidence chain, conflict history, event timeline |
| Agent interface | MCP (13 tools) | MCP with record/query/why/timeline/conflicts/resolve |
| Work-memory overlay | Yes (`LESSONS.md`, sidecar) | Superseded by first-class fact memory |
| Export | JSON/HTML/SVG/GraphML/Obsidian/Cypher | JSON + JSONL + GraphML/Cypher, same safety |
| License | Apache-2.0 (+ MIT legacy) | Compatible; attribution required for copied code |

**Conclusion:** Graphify gives MemoryMesh a proven extraction and graph substrate, but not the memory semantics. The valuable, defensible core of MemoryMesh is the **temporal fact ledger + conflict arbitration + provenance-aware retrieval** layered on top.

---

## 12. Reuse assessment

| Area | Reuse rating | Recommendation |
|---|---|---|
| Node-link graph format | **High** | Adopt; extend with temporal fields in a namespaced way |
| `normalize_id` / `make_id` | **High** | Copy with attribution (small, self-contained, well-tested) |
| Confidence tiers + scores | **High** | Adopt the enum and rubric |
| `also_seen` provenance pattern | **High** | Generalize into a proper evidence table |
| `validate.py` style | **High** | Adapt required-field/enum/endpoint checks |
| Dedup guards (`dedup.py`) | **Medium-High** | Adapt the guard logic; a simpler matcher is enough for MVP |
| MCP server shape (`serve.py`) | **High** | Reimplement the tool contract pattern, not the 4k-line module |
| Query ranking (`_score_query`, `_pick_seeds`) | **Medium** | Borrow ideas; MemoryMesh's ranking is temporal/status-aware |
| Clustering (Leiden/Louvain) | **Medium** | Optional; useful for graph views and reports |
| Work memory (`reflect.py`) | **Medium** | Borrow decay/corroboration/overlay separation, not storage |
| AST extractors (`extract.py`) | **Low-Medium** | Heavy; for MVP ingest Graphify `graph.json` instead |
| `build_merge` / cache | **Low-Medium** | MemoryMesh needs append-only history, not replacement |
| HTML/SVG/Obsidian exporters | **Low** | Nice-to-have; not core to the hackathon |

---

## 13. Evidence index

| Claim | Evidence |
|---|---|
| Pipeline and module responsibilities | `ARCHITECTURE.md:5-39` |
| Three passes and language coverage | `docs/how-it-works.md:5-22` |
| Graph output schema version | `graphify/export.py:202` |
| Node/edge required fields and enums | `graphify/validate.py:4-7` |
| Confidence defaults and rubric | `graphify/export.py:215-223`, `docs/how-it-works.md:34-50` |
| `also_seen` semantics | `graphify/build.py:267-337`, `docs/how-it-works.md:100` |
| Hyperedges | `graphify/export.py:226-240`, `614-618` |
| ID normalization recipe | `graphify/ids.py:1-114`, `221-228` |
| Dedup strategy and guards | `graphify/dedup.py:1-237` |
| MCP tool list and `project_path` | `graphify/serve.py:3393-3613` |
| Query scoring / seed selection | `graphify/serve.py:667-1239`, `2016-2101` |
| Work memory outcomes | `graphify/ingest.py:319-343`, `graphify/reflect.py:1-54` |
| Reflection decay and buckets | `graphify/reflect.py:3-54`, `275-342` |
| Export robustness and shrink guard | `graphify/export.py:386-639` |
| License and attribution | `LICENSE`, `LICENSE-MIT`, `NOTICE`, `pyproject.toml` |
| Version and Python floor | `pyproject.toml` (`0.9.126`, `>=3.11.5,<3.15`) |

---

## 14. Bottom line

Graphify is a strong **knowledge-graph extraction and navigation toolkit**. It is not a memory system in the MemoryMesh sense: it has no notion of when a fact was true, when it was believed, what replaced it, or what contradicts it. Its graph is a snapshot; MemoryMesh needs a ledger.

The pragmatic path is:

1. **Do not fork Graphify.** Use it as an optional upstream extractor.
2. **Reuse its proven primitives** — ID normalization, confidence model, validation style, evidence folding, MCP tool shape, and JSON export safety.
3. **Build the MemoryMesh core as an event-sourced, bitemporal fact store** with SQLite, a NetworkX projection, and a conflict/arbitration engine.
4. **Expose it to agents through MCP** so recording and querying memory is a first-class tool call, not a side effect of chat history.

That combination is achievable in a 24–48 hour hackathon and is genuinely differentiated from Graphify.
