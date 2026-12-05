"""Provider-independent AI & embedding layer (offline-first with optional Gemini enrichment)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

import numpy as np

from .clock import utcnow_iso
from .repo.git_connector import redact_secrets

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}|[0-9]{2,}")
CAMEL_SPLIT_RE = re.compile(r"([a-z])([A-Z])")


def _split_camel_snake(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(text or ""):
        low = raw.lower()
        tokens.append(low)
        for part in CAMEL_SPLIT_RE.sub(r"\1_\2", raw).replace("-", "_").split("_"):
            p = part.lower().strip()
            if len(p) >= 2 and p != low:
                tokens.append(p)
    return tokens


class EmbeddingProvider(ABC):
    name: str = "base"
    dim: int = 256

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Return ``float32`` L2-normalized matrix of shape ``(len(texts), dim)``."""


class LocalHashEmbeddingProvider(EmbeddingProvider):
    """Fast, deterministic offline embedding over identifier + character trigram hashes."""

    name = "local-hash-256"

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self._tok_cache: dict[str, tuple[int, tuple[int, ...]]] = {}

    def _hash_token(self, tok: str) -> tuple[int, tuple[int, ...]]:
        cached = self._tok_cache.get(tok)
        if cached is not None:
            return cached
        h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "little") % self.dim
        tris: tuple[int, ...] = ()
        if len(tok) >= 4:
            tris = tuple(
                int.from_bytes(
                    hashlib.blake2b(tok[i : i + 3].encode("utf-8"), digest_size=4).digest(),
                    "little",
                )
                % self.dim
                for i in range(len(tok) - 2)
            )
        entry = (h, tris)
        if len(self._tok_cache) < 100_000:
            self._tok_cache[tok] = entry
        return entry

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            toks = _split_camel_snake(text)
            if not toks:
                continue
            vec = mat[row_idx]
            for tok in toks[:240]:
                h_idx, tri_idxs = self._hash_token(tok)
                vec[h_idx] += 1.5
                for tri_idx in tri_idxs:
                    vec[tri_idx] += 0.35
            norm = float(np.linalg.norm(vec))
            if norm > 0.0:
                vec /= norm
        return mat


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Optional Gemini embedding provider with batching, retries, and local fallback."""

    name = "gemini-embedding"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "text-embedding-004",
        timeout: int = 15,
        retries: int = 2,
    ) -> None:
        self.api_key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        self.model = model
        self.timeout = timeout
        self.retries = retries
        self.dim = 768
        self._fallback = LocalHashEmbeddingProvider(dim=256)

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        if not self.api_key:
            self.name = self._fallback.name
            self.dim = self._fallback.dim
            return self._fallback.embed_texts(texts)

        vectors: list[np.ndarray] = []
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents"
            f"?key={self.api_key}"
        )
        try:
            for start in range(0, len(texts), 32):
                batch = texts[start : start + 32]
                payload = {
                    "requests": [
                        {
                            "model": f"models/{self.model}",
                            "content": {"parts": [{"text": t[:3000]}]},
                        }
                        for t in batch
                    ]
                }
                body = json.dumps(payload).encode("utf-8")
                resp_data = None
                for attempt in range(self.retries + 1):
                    req = urllib.request.Request(
                        url,
                        data=body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                            resp_data = json.loads(resp.read().decode("utf-8"))
                        break
                    except urllib.error.HTTPError as exc:
                        if exc.code in {429, 500, 502, 503, 504} and attempt < self.retries:
                            time.sleep(0.5 * (2**attempt))
                            continue
                        raise
                for item in (resp_data or {}).get("embeddings", []):
                    arr = np.asarray(item.get("values") or [], dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 0.0:
                        arr /= norm
                    vectors.append(arr)
            if len(vectors) == len(texts) and vectors:
                self.dim = len(vectors[0])
                return np.vstack(vectors)
        except Exception:
            pass
        self.name = self._fallback.name
        self.dim = self._fallback.dim
        return self._fallback.embed_texts(texts)


def default_embedding_provider(use_api: bool = False) -> EmbeddingProvider:
    if use_api and os.environ.get("GEMINI_API_KEY"):
        return GeminiEmbeddingProvider()
    return LocalHashEmbeddingProvider()


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def answer_question(
        self,
        question: str,
        facts: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Generate a provenance-grounded response strictly from retrieved facts and chunks."""


class DeterministicAIProvider(LLMProvider):
    """Offline deterministic synthesis citing only verified facts and code/doc line ranges."""

    name = "deterministic"

    def answer_question(
        self,
        question: str,
        facts: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not facts and not chunks:
            return {
                "provider": self.name,
                "used_llm": False,
                "answer": (
                    "Insufficient evidence in the ingested repository to answer this question "
                    "reliably without guessing."
                ),
            }

        lines: list[str] = []
        if facts:
            lines.append("**Structural & temporal facts backed by repository evidence:**")
            for f in facts[:7]:
                sources = ", ".join(f.get("citations") or f.get("sources") or ["unrecorded"])
                tier = "EXTRACTED" if float(f.get("confidence", 0.0)) >= 0.9 else "INFERRED"
                status = f.get("status", "asserted")
                lines.append(
                    f"- **{f['statement']}** (`{status}`, `{tier}` {float(f.get('confidence', 0)):.2f}) "
                    f"— source: `{sources}`"
                )
        if chunks:
            lines.append("")
            lines.append("**Relevant code / documentation excerpts:**")
            for ch in chunks[:4]:
                loc = f"{ch['file_path']}:L{ch['start_line']}-L{ch['end_line']}"
                sym = ch.get("symbol_name") or ch["file_path"]
                preview = " ".join(str(ch.get("text", "")).splitlines()[:3])[:180].strip()
                lines.append(f"- `{loc}` (`{sym}`): {preview}")

        lines.append("")
        lines.append("Every point above is directly grounded in the cited repository paths and line ranges.")
        return {"provider": self.name, "used_llm": False, "answer": "\n".join(lines)}


class GeminiAIProvider(LLMProvider):
    """Optional Gemini synthesis over retrieved evidence (bounded context, cached, auto-fallback)."""

    name = "gemini"
    _cache: dict[str, str] = {}

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int = 20,
        retries: int = 2,
    ) -> None:
        self.api_key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        self.timeout = timeout
        self.retries = retries
        self._fallback = DeterministicAIProvider()

    def answer_question(
        self,
        question: str,
        facts: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not facts and not chunks:
            return self._fallback.answer_question(question, facts, chunks)
        if not self.api_key:
            return self._fallback.answer_question(question, facts, chunks)

        fact_lines = [
            f"- {f['statement']} [status={f.get('status')}, conf={f.get('confidence'):.2f}, cite={','.join(f.get('citations') or f.get('sources') or [])}]"
            for f in facts[:12]
        ]
        chunk_lines = [
            f"[{c['file_path']}:L{c['start_line']}-L{c['end_line']} {c.get('symbol_name') or ''}]\n{str(c.get('text', ''))[:900]}"
            for c in chunks[:5]
        ]
        context = ("FACTS:\n" + "\n".join(fact_lines) + "\n\nCODE/DOC CHUNKS:\n" + "\n---\n".join(chunk_lines))[:12000]
        prompt = (
            "Answer the engineering question using ONLY the facts and code/doc excerpts below. "
            "Cite exact file paths and line ranges (`path:L1-L2`) for every claim, distinguish "
            "confirmed facts from inferred claims or open conflicts, and state plainly if evidence "
            f"is insufficient.\n\nQuestion: {question}\n\n{context}"
        )
        cache_key = hashlib.sha256(f"{self.model}|{prompt}".encode("utf-8")).hexdigest()
        if cache_key in self._cache:
            return {"provider": f"gemini/{self.model}", "used_llm": True, "answer": self._cache[cache_key], "cached": True}

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            f"?key={self.api_key}"
        )
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        last_err: Exception | None = None
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"}, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                answer = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
                if answer:
                    self._cache[cache_key] = answer
                    return {"provider": f"gemini/{self.model}", "used_llm": True, "answer": answer}
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code in {429, 500, 502, 503, 504} and attempt < self.retries:
                    time.sleep(0.5 * (2**attempt))
                    continue
                break
            except Exception as exc:
                last_err = exc
                if attempt < self.retries:
                    time.sleep(0.5 * (2**attempt))
                    continue
                break

        fb = self._fallback.answer_question(question, facts, chunks)
        fb["fallback_reason"] = redact_secrets(str(last_err))
        return fb


def save_chunk_embeddings(
    conn: sqlite3.Connection,
    project_id: str,
    chunk_rows: list[tuple[str, str]],
    provider: EmbeddingProvider,
) -> int:
    """Compute and persist float32 embeddings into ``chunk_embeddings`` inside one transaction."""

    if not chunk_rows:
        return 0
    ids = [cid for cid, _ in chunk_rows]
    texts = [txt for _, txt in chunk_rows]
    vecs = provider.embed_texts(texts)
    now = utcnow_iso()
    with conn:
        for cid, vec in zip(ids, vecs):
            conn.execute(
                "INSERT OR REPLACE INTO chunk_embeddings(chunk_id, project_id, provider, dim, vector_blob, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, project_id, provider.name, int(vec.shape[0]), vec.tobytes(), now),
            )
    return len(ids)
