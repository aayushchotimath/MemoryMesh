"""Pluggable structural code parser contract and shared lexical utilities."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ParsedSymbol:
    label: str
    entity_type: str  # class | function | method | module | api_endpoint | interface
    file_path: str
    line_start: int
    line_end: int
    signature: str = ""
    is_exported: bool = False
    is_test: bool = False


@dataclass
class ParsedRelation:
    source_label: str
    source_type: str
    predicate: str  # contains | defines | imports | calls | inherits | implements | tested_by | configured_by
    target_label: str
    target_type: str
    file_path: str
    line_start: int
    line_end: int
    confidence: float
    tier: str  # EXTRACTED | INFERRED
    parser: str
    excerpt: str = ""


@dataclass
class ParsedChunk:
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str
    chunk_kind: str  # code | doc | config
    language: str
    text: str


@dataclass
class FileParseResult:
    file_path: str
    language: str
    parser: str
    symbols: list[ParsedSymbol] = field(default_factory=list)
    relations: list[ParsedRelation] = field(default_factory=list)
    chunks: list[ParsedChunk] = field(default_factory=list)
    parse_error: str | None = None


def is_test_path(rel_path: str) -> bool:
    low = rel_path.lower()
    name = low.rsplit("/", 1)[-1]
    return (
        "/tests/" in f"/{low}"
        or "/test/" in f"/{low}"
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.go", "test.java", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js"))
    )


def strip_c_comments_and_strings(text: str, *, backticks: bool = True) -> str:
    """Replace C-style comments and quoted literals with spaces while preserving newlines."""

    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n and not (text[i] == "*" and (i + 1 < n and text[i + 1] == "/")):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
        elif ch in ('"', "'") or (backticks and ch == "`"):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n and quote != "`":
                    out.append("  ")
                    i += 2
                    continue
                if c == quote:
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if c == "\n" else " ")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def brace_block_end_line(clean_text: str, open_brace_pos: int, fallback_line: int) -> int:
    """Find 1-based line number of the closing brace matching ``open_brace_pos``."""

    if open_brace_pos < 0 or open_brace_pos >= len(clean_text) or clean_text[open_brace_pos] != "{":
        return fallback_line
    depth = 0
    pos = open_brace_pos
    n = len(clean_text)
    while pos < n:
        ch = clean_text[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return clean_text.count("\n", 0, pos) + 1
        pos += 1
    return fallback_line


def slice_lines(raw_lines: list[str], start_line: int, end_line: int, max_chars: int = 1600) -> str:
    s = max(1, start_line) - 1
    e = min(len(raw_lines), max(start_line, end_line))
    snippet = "\n".join(raw_lines[s:e]).strip()
    return snippet[:max_chars]


CALL_BLACKLIST = {
    "if", "for", "while", "switch", "catch", "return", "sizeof", "typeof", "new", "delete",
    "super", "this", "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple",
    "print", "range", "enumerate", "zip", "isinstance", "issubclass", "hasattr", "getattr",
    "setattr", "type", "repr", "sorted", "reversed", "min", "max", "sum", "any", "all",
    "make", "append", "cap", "copy", "close", "panic", "recover", "require", "console",
}

IDENT_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{1,48})\s*\(")


def extract_calls_from_slice(clean_slice: str, skip_names: set[str] | None = None) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    skip = CALL_BLACKLIST | (skip_names or set())
    for m in IDENT_CALL_RE.finditer(clean_slice):
        name = m.group(1)
        if name in skip or name in seen:
            continue
        seen.add(name)
        found.append(name)
    return found


class LanguageParser(ABC):
    """Contract for structural language parsers (stdlib AST, Tree-sitter, or lexical)."""

    name: str = "base"
    languages: tuple[str, ...] = ()

    @abstractmethod
    def parse(self, rel_path: str, source: str, language: str) -> FileParseResult:
        """Parse ``source`` for repository file ``rel_path``."""


class ParserRegistry:
    """Registry mapping languages to active parsers (extensible without rewriting pipeline)."""

    def __init__(self) -> None:
        self._parsers: dict[str, LanguageParser] = {}

    def register(self, parser: LanguageParser) -> None:
        for lang in parser.languages:
            self._parsers[lang.lower()] = parser

    def get(self, language: str) -> LanguageParser | None:
        return self._parsers.get(language.lower())

    def supported_languages(self) -> list[str]:
        return sorted(self._parsers.keys())
