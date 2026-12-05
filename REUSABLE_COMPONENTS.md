# Reusable Components and Licensing

**Purpose:** Identify what MemoryMesh can reuse from Graphify and the wider open-source ecosystem, how to reuse it, the effort involved, and the licensing obligations.

**Scope:** Graphify inspected at commit `32836e2` (v0.9.126), licensed Apache-2.0 with MIT-licensed legacy portions. All recommendations assume MemoryMesh will be distributed as source (hackathon submission, GitHub repo, or demo).

---

## 1. Reuse philosophy

There are five distinct reuse modes. Confusing them is how projects accidentally inherit maintenance burden or license risk.

| Mode | Definition | When to use |
|---|---|---|
| **Copy** | Take a small, self-contained file/function, preserve notices, adapt lightly | Utilities with no heavy dependencies |
| **Adapt** | Port the logic into MemoryMesh's own module, with attribution | Logic is valuable but coupling is wrong |
| **Depend** | Add the upstream package as a runtime dependency | Stable, permissively licensed, actively maintained |
| **Pattern** | Reimplement the idea/contract, not the code | Large modules, different semantics, or license caution |
| **Reference** | Read for design insight only; write fresh code | Complex internals, no code reuse |

**Rule of thumb:** copy small (<300 LOC) self-contained utilities; adapt algorithms; depend on libraries; reimplement architectures. Never vendor a 4,000-line module "just in case."

---

## 2. High-value reusable pieces

### 2.1 Canonical ID normalization — **Copy**

| Attribute | Value |
|---|---|
| Source | `graphify/ids.py` (`normalize_id`, `make_id`, `decl_salt`) |
| Size | ~230 LOC, no heavy dependencies (stdlib only) |
| What it does | Unicode-safe, idempotent, caseless-stable ID normalization; fixed `İ`/combining-mark edge cases; collision salting |
| Why reuse | MemoryMesh entity keys must be stable across extractors and runs; this recipe is battle-tested |
| Reuse mode | **Copy** the functions (or a trimmed subset) into `src/memorymesh/ids.py` |
| Effort | 30 minutes |
| Risk | Low |
| License | Apache-2.0; keep the copyright header and add a NOTICE entry |

**Adaptation note:** MemoryMesh should prefix entity IDs by type (`ent_<hash>` or `type:normalized`). Do not reuse Graphify's file-stem assumptions; they are code-graph specific.

### 2.2 Extraction validation style — **Adapt**

| Attribute | Value |
|---|---|
| Source | `graphify/validate.py` |
| Size | ~110 LOC |
| What it does | Collects all schema errors instead of failing fast; checks required fields, enums, string IDs, endpoint existence |
| Why reuse | The "collect all errors, then raise" pattern produces excellent ingestion feedback |
| Reuse mode | **Adapt** into `src/memorymesh/validation.py` |
| Effort | 1 hour |
| Risk | Low |
| License | Apache-2.0 |

MemoryMesh's validator must add time invariants, object XOR, evidence presence, status transitions, and predicate-registry checks (see `GRAPH_SCHEMA.md` §B9).

### 2.3 Confidence model — **Adopt semantics**

| Attribute | Value |
|---|---|
| Source | `graphify/export.py` (`_CONFIDENCE_SCORE_DEFAULTS`), `docs/how-it-works.md:34-50` |
| What it does | Three tiers (`EXTRACTED`, `INFERRED`, `AMBIGUOUS`) plus a discrete score rubric for inferred edges |
| Why reuse | Familiar to coding agents; forces honest uncertainty; avoids the meaningless `0.5` default |
| Reuse mode | **Adopt** the enum and rubric; implement in MemoryMesh models |
| Effort | 30 minutes |
| Risk | Low |
| License | Semantics are not copyrightable; no obligation, but cite the inspiration |

**Recommended mapping for MemoryMesh ingestion:**

| Source | Tier | Score |
|---|---|---|
| Human assertion with evidence | `EXTRACTED` | 1.0 |
| Code/commit fact | `EXTRACTED` | 0.9–1.0 |
| Curated doc/ADR | `EXTRACTED` | 0.8–0.95 |
| Heuristic extraction | `INFERRED` | 0.55–0.85 |
| LLM inference | `INFERRED` | 0.55–0.8 |
| Ambiguous/conflicting | `AMBIGUOUS` | ≤0.4 |

### 2.4 `also_seen` evidence folding — **Adapt into a real evidence table**

| Attribute | Value |
|---|---|
| Source | `graphify/build.py:267-337` (`_EVIDENCE_KEYS`, `_fold_also_seen`, `_evidence_sort_key`) |
| What it does | When the same edge is observed multiple times, keeps the highest-confidence copy and stores every other copy's provenance in `also_seen`, weakest first |
| Why reuse | This is the seed of a provenance model; MemoryMesh generalizes it |
| Reuse mode | **Adapt** the concept: one `evidence` row per observation, joined via `fact_evidence`; keep an `also_seen` array in the export for compatibility |
| Effort | 2 hours |
| Risk | Low |
| License | Apache-2.0 if code is copied; the concept alone needs no license |

**Improvement over Graphify:** record `role` (`supports`, `contradicts`, `context`) and `content_hash` per evidence row. Graphify's `also_seen` cannot express contradiction.

### 2.5 Safe graph serialization — **Adapt**

| Attribute | Value |
|---|---|
| Source | `graphify/export.py` (`to_json`, `_write_graph_json_atomic`, `prune_dangling_edges`, `_sanitize_non_finite_json`), `graphify/paths.py` (`write_json_atomic`, `write_text_atomic`) |
| What it does | Atomic writes, canonical key order, non-finite float sanitization, dangling-edge pruning, shrink guard, deterministic output |
| Why reuse | Prevents corrupted memory exports and noisy diffs; cheap to implement |
| Reuse mode | **Adapt** the invariants; a small `export.py` is enough |
| Effort | 2–3 hours |
| Risk | Low |
| License | Apache-2.0 if copied |

**Must-keep invariant:** never overwrite an existing export with a smaller one unless explicitly forced. For MemoryMesh this protects against a partially replayed projection.

### 2.6 Entity deduplication guards — **Adapt subset**

| Attribute | Value |
|---|---|
| Source | `graphify/dedup.py` |
| What it does | Jaro-Winkler / Damerau-Levenshtein / MinHash + union-find, with guards for short labels, numeric tokens, content-token swaps, and cross-file file-anchored entities |
| Why reuse | The **guards** are the valuable part; naive fuzzy matching over-merges entities |
| Reuse mode | **Adapt** a subset: exact → alias → Jaro-Winkler (threshold ~0.92) with length/first-char/numeric guards → optional LLM gray-zone tiebreak |
| Effort | 3–4 hours (or 1 hour for a minimal version) |
| Risk | Medium — over-merging corrupts memory; keep merges reversible via events |
| License | Apache-2.0 if copied; `rapidfuzz` is MIT |
| Dependency | `rapidfuzz>=3.9` |

**MVP shortcut:** skip MinHash and union-find. Use exact normalized match + alias table + one fuzzy pass with conservative guards. Log every merge as an event so it can be undone.

### 2.7 MCP tool contract — **Pattern**

| Attribute | Value |
|---|---|
| Source | `graphify/serve.py:3393-3613` (tool schemas, `project_path` injection) |
| What it does | Declares 13 tools with JSON schemas; injects an optional `project_path` into every tool for multi-project support |
| Why reuse | The contract shape is proven with real coding agents; the `project_path` pattern is elegant |
| Reuse mode | **Pattern** — reimplement in `src/memorymesh/mcp_server.py` using the official `mcp` SDK |
| Effort | 3–4 hours |
| Risk | Low |
| License | No code copied; no obligation |
| Dependency | `mcp>=1.2` (MIT) |

Do **not** vendor `serve.py`. It is thousands of lines, tightly coupled to graph loading and search internals, and most of it is irrelevant to MemoryMesh.

### 2.8 Query scoring and seed selection — **Pattern / partial adapt**

| Attribute | Value |
|---|---|
| Source | `graphify/serve.py` (`_compute_idf`, `_score_nodes`, `_score_query`, `_pick_seeds`, `_trigram_candidates`, `_subgraph_to_text`) |
| What it does | IDF-weighted lexical scoring, seed selection with a score gap ratio, trigram candidate narrowing, token-budgeted rendering |
| Why reuse | Pure lexical retrieval over 10k facts is fast and good enough for the hackathon; graph expansion adds context |
| Reuse mode | **Pattern** — implement a simpler version: FTS5 BM25 → entity linking → BFS expansion → budgeted render |
| Effort | 4–6 hours |
| Risk | Medium — ranking is easy to get subtly wrong; keep it explainable |
| License | No code copied |

**MVP recommendation:** let SQLite FTS5 do lexical ranking; use NetworkX only for expansion from top entities. Do not port Graphify's full scoring stack.

### 2.9 Work-memory decay and corroboration — **Adapt concept**

| Attribute | Value |
|---|---|
| Source | `graphify/reflect.py` (`_decay`, `_finalize_sources`, `_PROVENANCE_CAP`, `_DEFAULT_HALF_LIFE_DAYS = 30.0`) |
| What it does | Time-decays outcome signals, buckets nodes into preferred/tentative/contested, caps provenance, writes a derived overlay |
| Why reuse | Time decay and corroboration are directly useful for MemoryMesh's ranking and confidence updates |
| Reuse mode | **Adapt concept**, not code |
| Effort | 1–2 hours |
| Risk | Low |
| License | No code copied if reimplemented |

**Use in MemoryMesh:**

- Confidence can decay for volatile predicates (`status`, `owner`) but **not** for historical facts (`valid_from` is fixed).
- Corroboration count = independent evidence sources, not repeated ingestions of the same source (use `content_hash`).
- Never decay a fact into non-existence; decay affects ranking, not truth.

### 2.10 SHA-256 incremental cache — **Pattern**

| Attribute | Value |
|---|---|
| Source | `graphify/cache.py`, docs "SHA256 cache" |
| What it does | Content-hash per file; skips unchanged extraction |
| Why reuse | Re-ingestion of a 5,000-file repo should be cheap |
| Reuse mode | **Pattern** — store `(source_uri, content_hash, adapter_version)` and skip unchanged |
| Effort | 1–2 hours |
| Risk | Low |
| License | No code copied |

### 2.11 Clustering — **Optional, choose permissive libraries**

| Attribute | Value |
|---|---|
| Source | `graphify/cluster.py` |
| What it does | Leiden via `graspologic`, Louvain fallback, cohesion scores, hub exclusion |
| Why reuse | Nice graph-view grouping; not core to memory semantics |
| Reuse mode | **Optional**; use `networkx.algorithms.community.louvain_communities` (BSD-3) for the MVP |
| Effort | 1 hour |
| Risk | Low |
| License | NetworkX BSD-3; `graspologic` MIT; **avoid** `leidenalg`/`python-igraph` (GPL) unless you accept GPL obligations |

### 2.12 Structural analysis — **Pattern**

| Attribute | Value |
|---|---|
| Source | `graphify/analyze.py` (`god_nodes`, `surprising_connections`, `graph_diff`), `affected.py` |
| What it does | Hub detection, cross-community edges, graph diffs, reverse traversal |
| Why reuse | Useful for a "what changed in our beliefs?" report and for demo visuals |
| Reuse mode | **Pattern** |
| Effort | 1–2 hours |
| Risk | Low |
| License | No code copied |

### 2.13 Security escaping patterns — **Adapt**

| Attribute | Value |
|---|---|
| Source | `graphify/export.py` (`_cypher_escape`, `_yaml_str`, `_strip_xml_illegal`), `graphify/security.py` |
| What it does | Escapes Cypher, YAML, XML; validates URLs/paths; sanitizes labels; caps file sizes |
| Why reuse | MemoryMesh renders untrusted content into Markdown/HTML/JSON; escaping matters |
| Reuse mode | **Adapt** the relevant escapes for your output formats |
| Effort | 1–2 hours |
| Risk | Low |
| License | Apache-2.0 if copied |

### 2.14 Atomic file writes — **Copy/adapt**

| Attribute | Value |
|---|---|
| Source | `graphify/paths.py` (`write_json_atomic`, `write_text_atomic`, `_atomic_replace`) |
| What it does | Write to a temp file, fsync, atomic replace |
| Why reuse | A crash mid-export must not destroy the last good memory snapshot |
| Reuse mode | **Copy** the small helper or use `os.replace` directly |
| Effort | 20 minutes |
| Risk | Low |
| License | Apache-2.0 |

---

## 3. Component decision matrix

| Component | Value | Effort | Risk | Decision |
|---|---|---|---|---|
| `ids.py` normalization | High | Low | Low | **Copy** |
| `validate.py` style | High | Low | Low | **Adapt** |
| Confidence enum/rubric | High | Low | Low | **Adopt** |
| `also_seen` → evidence | High | Medium | Low | **Adapt** |
| Safe JSON export | High | Medium | Low | **Adapt** |
| Dedup guards | Medium-High | Medium | Medium | **Adapt subset** |
| MCP tool contract | High | Medium | Low | **Pattern** |
| Query scoring | Medium | High | Medium | **Pattern (simplify)** |
| Reflect decay | Medium | Low | Low | **Adapt concept** |
| SHA-256 cache | Medium | Low | Low | **Pattern** |
| Clustering | Low-Medium | Low | Low | **NetworkX Louvain** |
| Analysis helpers | Low-Medium | Low | Low | **Pattern** |
| Security escapes | Medium | Low | Low | **Adapt** |
| Atomic writes | High | Low | Low | **Copy/adapt** |
| `extract.py` AST pipeline | Low (for MVP) | Very high | High | **Do not reuse**; ingest `graph.json` |
| `build.py` merge | Low | High | High | **Do not reuse**; wrong semantics |
| `serve.py` whole module | Low | High | Medium | **Do not vendor** |
| HTML/SVG exporters | Low | Medium | Low | **Skip** |

---

## 4. What **not** to reuse (and why)

### 4.1 The full extraction pipeline (`extract.py`)

Graphify's extraction is a large, language-specific system (33 Tree-sitter grammars, resolvers for C/C++/C#/Go/Java/Kotlin/Pascal/Ruby/Swift, JS/TS barrel resolution, SQL, Liquid, etc.). It is excellent, but:

- It produces a **code graph**, not engineering facts.
- It is expensive to understand and integrate.
- It changes frequently (cache schema 62 at inspection).
- The hackathon does not need it to prove the memory thesis.

**Instead:** ingest `graphify-out/graph.json` if available; otherwise use JSONL/Markdown adapters. Add a thin AST adapter later.

### 4.2 `build.py` merge semantics

`build_merge` **replaces** a re-extracted source's contribution. That is correct for a code graph but fundamentally wrong for memory: a corrected fact must not erase the fact it corrected. Do not port this logic. MemoryMesh's store is append-only.

### 4.3 The whole `serve.py`

It is a 4,000+ line MCP server with graph caching, multi-project contexts, query scoring, rendering, PR tools, and transport handling. Vendoring it would import far more complexity than MemoryMesh needs. Reimplement the **tool contract** and keep the server small.

### 4.4 Graphify branding and assets

Apache-2.0 grants copyright and patent rights, **not trademark rights**. Do not name the product "Graphify", use its logos, or imply endorsement. MemoryMesh is an independent system that can interoperate with Graphify.

### 4.5 LLM prompts and extraction specs

Graphify's semantic prompts are tuned for graph extraction. MemoryMesh's fact extraction and conflict adjudication need different prompts, different schemas, and stronger prompt-injection defenses. Write fresh prompts and version them.

---

## 5. Licensing analysis

### 5.1 Graphify's license

```
Graphify
Copyright 2026 Safi Shamsi and the Graphify contributors.

This product is licensed under the Apache License, Version 2.0 (see LICENSE).

Portions of this software were contributed under the MIT License prior to the
relicensing and remain available under those terms. The original MIT license
text is retained in LICENSE-MIT.
```

Source: `NOTICE`, `LICENSE`, `LICENSE-MIT`; `pyproject.toml` declares `license = "Apache-2.0"` and `license-files = ["LICENSE", "LICENSE-MIT", "NOTICE"]`.

### 5.2 Apache-2.0 obligations

If MemoryMesh copies or modifies Graphify code, it must:

1. **Include a copy of the Apache-2.0 license** in the distribution.
2. **Preserve the NOTICE file** and its attribution (or reproduce the attribution in a NOTICE/THIRD_PARTY_NOTICES file).
3. **State changes** — mark modified files and note that MemoryMesh is derived where applicable.
4. **Retain copyright, patent, trademark, and attribution notices** from the source.
5. **Grant the patent license** for contributions (automatic under Apache-2.0).
6. **Not use trademarks** of the licensor except as required for reasonable attribution.

Apache-2.0 is **permissive**: it allows commercial use, modification, distribution, and private use. It is compatible with GPLv3 (not GPLv2) and with MIT/BSD-style projects, provided the Apache terms are preserved for the Apache-licensed files.

### 5.3 MIT legacy portions

Some files were contributed under MIT before relicensing. The MIT text is retained in `LICENSE-MIT`. If you copy a file that carries an MIT header, keep that header and include the MIT text. If a file has no header, treat it as Apache-2.0 per the NOTICE.

### 5.4 Recommended MemoryMesh license

**Recommendation: license MemoryMesh under Apache-2.0.** Reasons:

- Zero friction when copying Graphify utilities.
- Explicit patent grant.
- Compatible with the permissive dependency set.
- Familiar to enterprise users.

If the team prefers MIT, that is workable, but copied Apache-2.0 files remain under Apache-2.0 and must retain their notices; the combined distribution should include both licenses.

### 5.5 Suggested `THIRD_PARTY_NOTICES.md`

```markdown
# Third-Party Notices

MemoryMesh includes code and ideas derived from the following projects.

## Graphify

Graphify
Copyright 2026 Safi Shamsi and the Graphify contributors.
Licensed under the Apache License, Version 2.0.
https://github.com/Graphify-Labs/graphify

Portions of Graphify were contributed under the MIT License prior to
relicensing; the MIT text is retained in `licenses/GRAPHIFY-LICENSE-MIT`.

Files adapted from Graphify:
- `src/memorymesh/ids.py` — adapted from `graphify/ids.py`
- `src/memorymesh/export.py` — serialization invariants adapted from `graphify/export.py`

Changes: adapted for MemoryMesh's temporal entity model and SQLite storage.

## Dependencies

| Package | License |
|---|---|
| networkx | BSD-3-Clause |
| pydantic | MIT |
| rapidfuzz | MIT |
| mcp | MIT |
| python-dateutil | Apache-2.0 / BSD-3-Clause |
| typer | MIT |
| rich | MIT |
| pytest | MIT |
| ruff | MIT |
| mypy | MIT |
| cytoscape.js (optional, CDN) | MIT |
```

Include the full Apache-2.0 text in `LICENSE` and the Graphify NOTICE text verbatim in `licenses/GRAPHIFY-NOTICE`.

### 5.6 Attribution in the README

```markdown
## Acknowledgements

MemoryMesh's ID normalization, confidence model, and evidence-folding ideas
were informed by [Graphify](https://github.com/Graphify-Labs/graphify)
(Apache-2.0, Copyright 2026 Safi Shamsi and the Graphify contributors).
MemoryMesh is an independent project and is not endorsed by Graphify Labs.
```

### 5.7 License audit commands

Before submission:

```powershell
# Python dependency license inventory (install pip-licenses first)
uv pip install pip-licenses
uv run pip-licenses --format=markdown --with-urls --order=license

# Or with pip
python -m pip install pip-licenses
pip-licenses --format=markdown --with-urls
```

Check for:
- GPL / AGPL / LGPL dependencies that would force copyleft.
- Unknown or missing licenses.
- Non-commercial or attribution-only licenses that conflict with the demo.

### 5.8 GPL trap: graph clustering

Graphify uses **graspologic** (MIT) for Leiden and falls back to NetworkX Louvain (BSD-3). Do **not** swap in:

- `leidenalg` — GPL-3.0
- `python-igraph` — GPL-2.0-or-later

If MemoryMesh is distributed under a permissive license and links these, the combined work may need to be GPL. For the hackathon, use `networkx.algorithms.community.louvain_communities` or skip clustering entirely.

### 5.9 Data and content licensing

- Repository content ingested during the demo may be proprietary. Do not commit real customer code or secrets into the demo dataset.
- Use synthetic or public-domain demo data.
- Store only redacted excerpts plus content hashes when handling sensitive sources.

---

## 6. Dependency recommendations (all free/permissive)

| Need | Recommended | License | Notes |
|---|---|---|---|
| Graph | `networkx>=3.4` | BSD-3-Clause | Projection, BFS, Louvain |
| Models/validation | `pydantic>=2.7` | MIT | Fact/entity/evidence models |
| Fuzzy matching | `rapidfuzz>=3.9` | MIT | Entity resolution |
| Dates | `python-dateutil>=2.9` | Apache-2.0 / BSD-3 | Parsing partial dates |
| MCP server | `mcp>=1.2` | MIT | stdio transport |
| CLI | `typer>=0.12` + `rich` | MIT | Ergonomics |
| Testing | `pytest`, `pytest-cov` | MIT | |
| Lint/type | `ruff`, `mypy` | MIT | |
| Optional graph UI | `cytoscape.js` via CDN | MIT | Static HTML |
| Optional AST | `tree-sitter` + grammars | MIT | Later phase |
| Storage | SQLite (stdlib) | Public domain | No dependency |
| Env manager | `uv` | Apache-2.0 / MIT | Fast, installs Python |

**Deliberately excluded for the MVP:**

- Vector databases / embedding models (cost, complexity, not needed to prove the thesis).
- ORMs (SQLAlchemy is fine but adds abstraction; raw `sqlite3` is clearer for a temporal schema).
- Web frameworks (FastAPI/Flask) — MCP stdio + CLI is enough; add HTTP only if needed.
- Cloud SDKs.

---

## 7. Reuse checklist

- [ ] Copy `ids.py` functions with the Apache header and a NOTICE entry.
- [ ] Adapt validation style; add temporal/evidence/status checks.
- [ ] Adopt confidence tiers and rubric.
- [ ] Generalize `also_seen` into `evidence` + `fact_evidence`.
- [ ] Implement safe atomic JSON export with a shrink guard.
- [ ] Adapt dedup guards; log every merge as an event.
- [ ] Reimplement the MCP tool contract; do not vendor `serve.py`.
- [ ] Simplify query retrieval to FTS5 + graph expansion.
- [ ] Borrow decay/corroboration concepts, not storage.
- [ ] Use NetworkX Louvain, not GPL Leiden libraries.
- [ ] Add `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`, and README attribution.
- [ ] Run a license inventory before submission.
