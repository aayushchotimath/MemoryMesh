# AI disclosure

Only details verified in the code or in this project's working sessions are
listed. Items the author needs to confirm are marked **[confirm]**.

## AI inside the product

**Default: no AI model is called.** With no API key set, every feature runs
offline and deterministically:

| Feature | Default implementation | File |
|---|---|---|
| Conflict scoring and recommendation | Weighted rules (authority, recency, confidence, corroboration, specificity). `policies.yaml` sets `auto_resolve: false` and `allow_llm: false` | `arbitration.py` |
| Claim extraction from text | Rule-based patterns | `extract.py` |
| Embeddings for repository search | `LocalHashEmbeddingProvider` (256-dimension hashes of identifiers and character trigrams; no model) | `ai.py` |
| Repository Q&A answer | `DeterministicAIProvider` — lists retrieved facts and cited code chunks; says "insufficient evidence" when nothing is found | `ai.py` |
| Code structure | Language parsers (Python `ast`, plus parsers for JS/TS, Go and Java) | `repo/parsers/` |

### Optional provider: Google Gemini

Gemini is used only if `GEMINI_API_KEY` is set. It is called over HTTPS at
`generativelanguage.googleapis.com/v1beta`.

| Use | Model (default) | Trigger | Fallback |
|---|---|---|---|
| Q&A synthesis over retrieved evidence | `GEMINI_MODEL`, else `gemini-2.5-flash` | Ask on a repository workspace with "Let Gemini write the answer" ticked | Deterministic answer |
| Prose extraction | `GEMINI_MODEL`, else `gemini-1.5-flash` | "Extract from text" with Gemini selected | Local rules |
| Embeddings | `text-embedding-004` | Repository mapping with "Use Gemini embeddings" ticked | Local hash embeddings |

- The prompt tells the model to answer only from the supplied facts and excerpts and
  to cite `path:L1-L2`. Context is capped at 12,000 characters.
- With Gemini on, question text and retrieved code/doc excerpts are sent to Google.
- **Not verified:** none of the Gemini paths were run against a live key for
  this submission. The two default model names differ. `gemini-1.5-flash` may no
  longer be served by Google, so set `GEMINI_MODEL` explicitly if you enable it.
- No other model provider is called by the code.

## AI-assisted development

- **Claude Code (Anthropic)** was used to design and build the Phase 2 web app and
  API. It also prepared this Phase 3 readiness branch: running checks, the
  packaging fix and its tests, and these documents. Claude models used across
  those sessions: Claude Opus 5.5, Claude Sonnet 5.5 and Claude Haiku 5.5.
- **Earlier phases:** the repository contains `ANTIGRAVITY_HANDOVER.md`, a handover
  written for Google Antigravity. This suggests it was used in earlier phases.
  **[confirm]** which tool and models built Phase 0–1.
- Design skills used in Phase 2: an Impeccable design-review hook (its cache was
  in `.impeccable/`) and design-guidance skills. These guided the work; they are
  not runtime dependencies.
- **[confirm]** any other AI tools used (code completion, image generation for
  `UID/` references, writing help).

The author reviewed and directed all AI-generated changes. Test and demo results
in `TEST_RESULTS.md` come from commands actually run, not from model output.

## Data sent to third parties

- **By default:** nothing, except git clones and GitHub API metadata requests
  when you map a GitHub repository.
- **With Gemini on:** question text and the retrieved repository excerpts are sent
  to Google.
