# MemoryMesh Backend — Architecture & Workflow Report

**MemoryMesh** is a local-first, bitemporal, conflict-aware engineering memory and repository intelligence backend written in Python and backed by a single SQLite database (`WAL` mode + `FTS5`).

Instead of silently overwriting old facts or hiding disagreements like conventional wikis and vector stores, MemoryMesh records **what was true**, **when it was true in the real world (`Valid Time`)**, **when the system learned it (`Transaction Time`)**, **which exact file/document proved it (`Provenance`)**, and **how competing claims were scored and resolved (`Conflict Arbitration`)**.

> [!NOTE]
> A matching Word document with rendered PNG diagrams is also saved at [BACKEND_ARCHITECTURE_AND_WORKFLOW.docx](file:///C:/Users/Aayush/Desktop/MemoryMesh/BACKEND_ARCHITECTURE_AND_WORKFLOW.docx) alongside [BACKEND_ARCHITECTURE_AND_WORKFLOW.md](file:///C:/Users/Aayush/Desktop/MemoryMesh/BACKEND_ARCHITECTURE_AND_WORKFLOW.md).

---

## 1. End-to-End Backend Architecture Flow

```mermaid
flowchart TD
    subgraph Inputs["1. Two Input Paths"]
        A1["Team Knowledge Claims<br/>Structured Claims / Prose / Graphify JSON"]
        A2["Code Repositories (Phase 1)<br/>GitHub URL (Optional GITHUB_TOKEN) or Local Git"]
    end

    subgraph Gate["2. Extraction, Preprocessing & Parsing"]
        B1["models.py & extract.py<br/>Evidence Gate + Rule/Gemini Extractor + Graphify"]
        B2["git_connector.py & preprocess.py<br/>Secret Scrub, Shallow Clone, .gitignore, Limits"]
        B3["repo/ingestor.py + Parallel Parsers<br/>Python AST, JS/TS, Go, Java, Docs & Configs"]
    end

    subgraph Core["3. Policy, Delta Cache & Arbitration Engine"]
        C1["store.py + policy.py (policies.yaml)<br/>Entity Resolution + Idempotency + 6 Outcomes"]
        C2["arbitration.py<br/>5-Factor Conflict Scoring (Manual Default)"]
        C3["expire_facts() + repo_file_cache<br/>Skip Unchanged SHA-256 / Expire Changed Files"]
    end

    subgraph Storage["4. Single-File SQLite Storage (Schema v2)"]
        D1["Append-Only Event Ledger (events.py)<br/>SHA-256 Hash Chain from GENESIS"]
        D2["Bitemporal Core (001_init.sql)<br/>entities, facts, evidence, conflicts, status_history"]
        D3["Repo Indexes (002_repo_intelligence.sql)<br/>repo_snapshots, code_chunks_fts (FTS5), chunk_embeddings"]
    end

    subgraph Outputs["5. Query, Graph & Intelligence APIs"]
        E1["query.py<br/>Current / as_of / as_known / Timeline / Provenance"]
        E2["graph.py & export.py<br/>NetworkX, Cytoscape JSON, Lazy project_subgraph(), Graphify"]
        E3["repo_query.py & ai.py<br/>Hybrid FTS5 + Cosine + BFS Impact + Diff"]
    end

    A1 --> B1 --> C1
    A2 --> B2 --> B3 --> C3 --> C1
    C1 <--> C2
    C1 --> D1
    C1 --> D2
    B3 --> D3
    D1 --> E1
    D2 --> E1
    D2 --> E2
    D3 --> E3
    D2 --> E3
```

---

## 2. Plain-English Workflow 1: Team Knowledge Claims & Conflict Arbitration

Whenever a claim enters [`store.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/store.py) (`record_fact()`), it follows four strict gates so no evidence-free claim or silent overwrite ever corrupts memory:

```mermaid
flowchart TD
    S["CandidateFact Input<br/>(Subject, Predicate, Object, Scope, Dates, Evidence)"] --> G1{"Has >= 1 Evidence<br/>with source URI?"}
    G1 -- "No" --> R1["REJECT<br/>Logged in ingest_results;<br/>0 facts created"]
    G1 -- "Yes" --> G2["Normalize Entities + Compute<br/>SHA-256 idempotency_key"]
    G2 --> G3{"idempotency_key<br/>already exists?"}
    G3 -- "Yes" --> R2["DUPLICATE (Strict No-Op)<br/>0 facts & 0 audit events written"]
    G3 -- "No" --> G4{"Check policies.yaml:<br/>Exclusive ('one') predicate<br/>& overlapping active fact?"}
    G4 -- "No (New or Multi-Valued)" --> R3["ADD or COEXIST<br/>Insert active fact + FACT_ASSERTED event"]
    G4 -- "Yes: Same Value" --> R4["Corroborate Existing Fact<br/>Attach extra evidence link"]
    G4 -- "Yes: Different Value" --> G5{"Explicit change mode<br/>or migration intent?"}
    G5 -- "Yes" --> R5["SUPERSEDE<br/>Mark old fact 'superseded', close valid_to,<br/>link supersedes_fact_id"]
    G5 -- "No (Competing Claim)" --> R6["CONFLICT<br/>Mark both claims 'contested' inside<br/>one open Conflict"]
    R6 --> ARB["arbitration.py<br/>Score Authority + Recency + Confidence<br/>+ Corroboration + Specificity"]
    ARB --> HUM["Human Decision in UI<br/>Resolve (Winner confirmed, Loser retracted)<br/>or Keep Unresolved (Audit event)"]
```

### Easy Step-by-Step Breakdown
1. **No Source, No Fact (`REJECT`):** Claims without at least one source reference (file, ADR, URL, commit) are refused and logged cleanly.
2. **Safe Re-Ingestion (`DUPLICATE`):** Re-running seeds or re-importing the same file hashes into `ingest_keys` and exits as a zero-write no-op.
3. **Policy Awareness ([`policies.yaml`](file:///C:/Users/Aayush/Desktop/MemoryMesh/policies.yaml)):** Multi-valued links (`depends_on`, `imports`, `calls`) coexist peacefully (`COEXIST`), while single-valued facts (`uses_runtime`, `uses_cache`, `owned_by`) check time & scope overlaps.
4. **History Preserved (`SUPERSEDE`):** Upgrading Python 3.10 to 3.12 closes the 3.10 interval at `2026-10-12` (`superseded`) instead of erasing it.
5. **Explainable Conflict Scoring (`CONFLICT`):** Disagreements (e.g., an ADR vs an untrusted chat message) remain visible as `contested`, scored deterministically across 5 weighted signals, and never auto-resolved without human sign-off.

---

## 3. Plain-English Workflow 2: Phase 1 Repository Intelligence Pipeline

Phase 1 ingests entire multi-language GitHub or local repositories incrementally without rebuilding everything on every commit:

```mermaid
sequenceDiagram
    participant U as Caller / UI
    participant G as git_connector.py
    participant P as preprocess.py
    participant I as repo/ingestor.py
    participant L as ThreadPool Parsers
    participant S as SQLite + FTS5 + Embeddings
    participant Q as repo_query.py / ai.py

    U->>G: Pass GitHub URL (+ optional GITHUB_TOKEN) or local path
    G->>G: Validate & scrub tokens (redact_secrets), fetch branch/SHA metadata
    G->>P: Shallow clone (filter blob >1MB, Windows longpaths=true) & checkout commit
    P->>P: Apply .gitignore, skip binaries/vendor, enforce max_files/max_file_bytes
    P->>I: Return ordered file list + language counts + skip reasons
    I->>S: Check SHA-256 hashes in repo_file_cache
    Note over I,S: Unchanged files = 0 DB writes<br/>Modified/deleted files = expire_facts() + clear stale keys/chunks
    I->>L: Parse changed code/docs/configs in parallel (Python AST, JS/TS, Go, Java, Markdown)
    L-->>I: Symbols, typed relations (EXTRACTED vs INFERRED) & code chunks
    I->>S: Batch write entities/facts/events (batch_size=8000) + FTS5 + 256-dim vectors
    I->>S: Finalize repo_snapshots checkpoint & run verify_chain() SHA-256 check
    U->>Q: Ask question / Analyze impact / Compare commits
    Q->>S: Run FTS5 BM25 + Cosine Vector Similarity + Graph Traversal / BFS
    Q-->>U: Grounded answer with file:line citations (or Insufficient Evidence refusal)
```

### Key Scalability Mechanisms Built into Phase 1
- **Single-Pass In-Memory Batch Cache ([`store.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/store.py)):** `record_facts_batch()` loads active entities, `ingest_keys`, active triples, evidence IDs, and last ledger hash **once** per batch call rather than reloading per SQLite commit chunk — keeping multi-chunk writes $O(N)$.
- **SQLite WAL + `PRAGMA synchronous=NORMAL` + ISO Fast-Path ([`db.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/db.py), [`clock.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/clock.py)):** Eliminates redundant per-chunk disk fsyncs and avoids invoking `dateutil.parser.parse()` on already-normalized 27-character UTC ISO timestamps.
- **Token-Memoized Embeddings ([`ai.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/ai.py)):** `LocalHashEmbeddingProvider` computes L2-normalized 256-dimensional vectors locally using `numpy` + identifier/trigram hash caching — zero external API calls needed (`GEMINI_API_KEY` is purely optional with automatic fallback).
- **SQL-Bounded Graph Projection ([`graph.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/graph.py)):** Large repos generate 10,000–35,000+ entities; `project_subgraph()` selects focus neighborhoods or highest-degree architectural hubs directly in SQL (`max_nodes=180, max_edges=320`) so Cytoscape stays responsive.

---

## 4. Plain-English Workflow 3: Bitemporal Time-Travel & Hybrid Q&A

```mermaid
flowchart LR
    Q["User Query + Timestamp / Scope"] --> AX{"Which Time Axis?"}
    AX -- "Current Belief" --> M1["status IN (asserted, confirmed, contested)"]
    AX -- "As Of (Valid Time)" --> M2["valid_from <= target < valid_to<br/>(What was true in the world?)"]
    AX -- "As Known (Transaction Time)" --> M3["Reconstruct status at timestamp from<br/>fact_status_history + pre-supersession valid_to<br/>(What did MemoryMesh know then?)"]

    RQ["Repository Question<br/>(ask_repository)"] --> S1["FTS5 BM25 Keyword Match"]
    RQ --> S2["256-dim Vector Cosine Score"]
    RQ --> S3["Structural Graph Facts"]
    S1 & S2 & S3 --> G{"Top evidence passes<br/>relevance guard?"}
    G -- "No" --> REF["Explicit Insufficient-Evidence Refusal<br/>(Never fabricates an answer)"]
    G -- "Yes" --> SYN["Deterministic Local Summary<br/>(or Optional Gemini API with Fallback)<br/>+ Exact file:Lstart-Lend Citations"]
```

---

## 5. SQLite Schema Overview (Schema v2 — 18 Tables)

```mermaid
erDiagram
    projects ||--o{ entities : owns
    projects ||--o{ facts : contains
    projects ||--o{ evidence : stores
    projects ||--o{ events : logs
    entities ||--o{ facts : subject_or_object
    facts ||--o{ fact_evidence : supported_by
    evidence ||--o{ fact_evidence : backs
    facts ||--o{ fact_status_history : transitions
    conflicts ||--o{ conflict_members : groups
    facts ||--o{ conflict_members : competes_in
    projects ||--o{ repositories : tracks
    repositories ||--o{ repo_snapshots : checkpoints
    projects ||--o{ repo_file_cache : caches_sha256
    projects ||--o{ code_chunks : indexes
    code_chunks ||--o| chunk_embeddings : vectorizes
```

| Backend File | Responsibility |
| --- | --- |
| [`db.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/db.py) | SQLite connection (`WAL`, `synchronous=NORMAL`, foreign keys) & Schema v1/v2 migrations |
| [`events.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/events.py) | Append-only SHA-256 hash-chained event ledger & `verify_chain()` tamper audit |
| [`store.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/store.py) | Write path: `record_fact()`, high-throughput `record_facts_batch()`, `expire_facts()` |
| [`arbitration.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/arbitration.py) | 5-factor conflict recommendation scoring, resolution, and deferral audit events |
| [`policy.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/policy.py) | Policy loader for [`policies.yaml`](file:///C:/Users/Aayush/Desktop/MemoryMesh/policies.yaml) |
| [`query.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/query.py) | Current, `as_of`, `as_known`, timeline, claim search, and provenance APIs |
| [`graph.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/graph.py) | NetworkX `MultiDiGraph`, Cytoscape JSON, and SQL-bounded `project_subgraph()` |
| [`export.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/export.py) & [`graphify.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/graphify.py) | Round-trip Graphify `graph.json` export & import adapters |
| [`extract.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/extract.py) | Conservative rule-based prose extractor + optional Gemini API extractor |
| [`git_connector.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo/git_connector.py) | GitHub metadata/ls-remote, shallow long-path clone, diffing, `redact_secrets()` |
| [`preprocess.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo/preprocess.py) | `.gitignore`, binary/vendor filter, language/monorepo detection, `max_files` caps |
| [`parsers/`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo/parsers/base.py) & [`docs_config.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo/docs_config.py) | Pluggable Python AST, JS/TS, Go, Java, manifest, CI, Docker, OpenAPI, Markdown parsers |
| [`ingestor.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo/ingestor.py) | Incremental SHA-256 pipeline, parallel parsing, FTS5 + embedding indexing |
| [`ai.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/ai.py) & [`repo_query.py`](file:///C:/Users/Aayush/Desktop/MemoryMesh/src/memorymesh/repo_query.py) | Local/Gemini embeddings, hybrid Q&A, BFS impact analysis, snapshot diffing |

---

## 6. Verified Scale & Benchmark Summary

All **49 automated tests** (`py -m pytest -q`) and Atlas CLI walkthroughs (`py demo/run_demo.py`, `py demo/run_demo.py --no-reset`) pass cleanly with `Hash chain verified: True` and `{'DUPLICATE': 7}` zero-write idempotency.

Five large public GitHub repositories were benchmarked (honestly capped at `max_files=1000`, marked `status="partial"`, without touching the clean Atlas demo DB):

| Repository | Commit SHA | Processed / Discovered | Symbols / Relations | Nodes / Active Edges | Time / Peak RAM | Provenance / Chain |
| --- | --- | --- | --- | --- | --- | --- |
| `django/django` | `6627fe5101` | `1,000` / `6,947` | `17,588` / `71,662` | `30,054` / `72,500` | `87.39s` / `338.28 MB` | `100.0%` / Verified |
| `microsoft/vscode` | `21d1e49b04` | `1,000` / `20,590` | `11,104` / `39,133` | `20,139` / `39,717` | `84.32s` / `193.62 MB` | `100.0%` / Verified |
| `langchain-ai/langchain` | `92755211c7` | `1,000` / `3,250` | `4,908` / `18,514` | `8,599` / `19,328` | `33.22s` / `98.83 MB` | `100.0%` / Verified |
| `pytorch/pytorch` | `686f3bdf7f` | `1,000` / `22,060` | `16,397` / `67,875` | `30,654` / `68,062` | `158.38s` / `334.26 MB` | `100.0%` / Verified |
| `kubernetes/kubernetes` | `2e9613925f` | `1,000` / `15,110` | `7,072` / `32,406` | `12,690` / `33,316` | `71.49s` / `157.37 MB` | `100.0%` / Verified |
