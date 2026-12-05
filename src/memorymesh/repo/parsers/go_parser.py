"""Go structural parser (package, imports, structs/interfaces, methods, functions, routes, calls, *_test.go)."""

from __future__ import annotations

import re

from .base import (
    FileParseResult,
    LanguageParser,
    ParsedChunk,
    ParsedRelation,
    ParsedSymbol,
    brace_block_end_line,
    extract_calls_from_slice,
    is_test_path,
    slice_lines,
    strip_c_comments_and_strings,
)

IMPORT_SINGLE_RE = re.compile(r'^\s*import\s+(?:[A-Za-z_.\w]*\s+)?"([^"]+)"', re.M)
IMPORT_BLOCK_RE = re.compile(r'import\s*\(([\s\S]*?)\)', re.M)
IMPORT_ITEM_RE = re.compile(r'(?:[A-Za-z_.\w]*\s+)?"([^"]+)"')
TYPE_RE = re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(struct|interface)\s*\{", re.M)
FUNC_RE = re.compile(
    r"^\s*func\s*(?:\(\s*[A-Za-z_]\w*\s+\*?([A-Za-z_]\w*)\s*\)\s*)?([A-Za-z_]\w*)\s*\(",
    re.M,
)
ROUTE_RE = re.compile(
    r'\.(?:Handle|HandleFunc|Get|Post|Put|Delete|Patch|GET|POST|PUT|DELETE)\(\s*"(/[^"]{1,100})"',
)


class GoParser(LanguageParser):
    name = "go-lexical"
    languages = ("go",)

    def parse(self, rel_path: str, source: str, language: str) -> FileParseResult:
        result = FileParseResult(file_path=rel_path, language="go", parser=self.name)
        raw_lines = source.splitlines()
        test_file = is_test_path(rel_path)

        if raw_lines:
            head_end = min(len(raw_lines), 50)
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=1,
                    end_line=head_end,
                    symbol_name=rel_path,
                    chunk_kind="code",
                    language="go",
                    text=slice_lines(raw_lines, 1, head_end),
                )
            )

        seen_imports: set[str] = set()
        for m in IMPORT_SINGLE_RE.finditer(source):
            pkg = m.group(1)
            if pkg not in seen_imports:
                seen_imports.add(pkg)
                ln = source.count("\n", 0, m.start()) + 1
                result.relations.append(
                    ParsedRelation(
                        source_label=rel_path,
                        source_type="file",
                        predicate="imports",
                        target_label=pkg,
                        target_type="module",
                        file_path=rel_path,
                        line_start=ln,
                        line_end=ln,
                        confidence=0.98,
                        tier="EXTRACTED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, ln, ln, 200),
                    )
                )
        for blk in IMPORT_BLOCK_RE.finditer(source):
            blk_line = source.count("\n", 0, blk.start()) + 1
            for item in IMPORT_ITEM_RE.finditer(blk.group(1)):
                pkg = item.group(1)
                if pkg not in seen_imports:
                    seen_imports.add(pkg)
                    ln = blk_line + blk.group(1).count("\n", 0, item.start())
                    result.relations.append(
                        ParsedRelation(
                            source_label=rel_path,
                            source_type="file",
                            predicate="imports",
                            target_label=pkg,
                            target_type="module",
                            file_path=rel_path,
                            line_start=ln,
                            line_end=ln,
                            confidence=0.98,
                            tier="EXTRACTED",
                            parser=self.name,
                            excerpt=slice_lines(raw_lines, ln, ln, 200),
                        )
                    )

        for m in ROUTE_RE.finditer(source):
            ln = source.count("\n", 0, m.start()) + 1
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="defines",
                    target_label=f"ROUTE {m.group(1)}",
                    target_type="api_endpoint",
                    file_path=rel_path,
                    line_start=ln,
                    line_end=ln,
                    confidence=0.92,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, ln, ln, 200),
                )
            )

        clean = strip_c_comments_and_strings(source, backticks=True)
        clean_lines = clean.splitlines()
        defined_map: dict[str, str] = {}

        for m in TYPE_RE.finditer(clean):
            tname, kind = m.groups()
            l1 = clean.count("\n", 0, m.start()) + 1
            l2 = brace_block_end_line(clean, m.end() - 1, min(len(raw_lines), l1 + 25))
            sym_lbl = f"{rel_path}::{tname}"
            defined_map[tname] = sym_lbl
            result.symbols.append(
                ParsedSymbol(
                    label=sym_lbl,
                    entity_type="class",
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    signature=f"type {tname} {kind}",
                    is_exported=tname[:1].isupper(),
                    is_test=test_file,
                )
            )
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="defines",
                    target_label=sym_lbl,
                    target_type="class",
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    confidence=0.98,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 200),
                )
            )
            # Embedded struct types on bare lines inside struct { ... }
            if kind == "struct":
                for line_idx in range(l1, min(l2, len(clean_lines)) - 1):
                    body_ln = clean_lines[line_idx].strip()
                    emb = re.match(r"^\*?([A-Za-z_][A-Za-z0-9_.]*)$", body_ln)
                    if emb:
                        result.relations.append(
                            ParsedRelation(
                                source_label=sym_lbl,
                                source_type="class",
                                predicate="inherits",
                                target_label=emb.group(1),
                                target_type="class",
                                file_path=rel_path,
                                line_start=line_idx + 1,
                                line_end=line_idx + 1,
                                confidence=0.90,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, line_idx + 1, line_idx + 1, 160),
                            )
                        )

        funcs: list[tuple[str, str, str, int, int]] = []
        for m in FUNC_RE.finditer(clean):
            recv, fname = m.groups()
            l1 = clean.count("\n", 0, m.start()) + 1
            brace_pos = clean.find("{", m.end())
            l2 = (
                brace_block_end_line(clean, brace_pos, min(len(raw_lines), l1 + 30))
                if brace_pos != -1
                else l1
            )
            if recv:
                flabel = f"{rel_path}::{recv}.{fname}"
                etype = "method"
                parent = defined_map.get(recv, rel_path)
                ptype = "class" if recv in defined_map else "file"
            else:
                flabel = f"{rel_path}::{fname}"
                etype = "function"
                parent = rel_path
                ptype = "file"
            defined_map[fname] = flabel
            funcs.append((flabel, etype, parent + "|" + ptype, l1, l2))

        for flabel, etype, parent_info, l1, l2 in funcs:
            parent_lbl, ptype = parent_info.split("|", 1)
            short = flabel.rsplit("::", 1)[-1].rsplit(".", 1)[-1]
            result.symbols.append(
                ParsedSymbol(
                    label=flabel,
                    entity_type=etype,
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    signature=f"func {short}(...)",
                    is_exported=short[:1].isupper(),
                    is_test=test_file,
                )
            )
            result.relations.append(
                ParsedRelation(
                    source_label=parent_lbl,
                    source_type=ptype,
                    predicate="defines",
                    target_label=flabel,
                    target_type=etype,
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    confidence=0.97,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 180),
                )
            )
            body_clean = "\n".join(clean_lines[max(0, l1 - 1) : l2])
            for callee in extract_calls_from_slice(body_clean, skip_names={short})[:14]:
                target_lbl = defined_map.get(callee, callee)
                result.relations.append(
                    ParsedRelation(
                        source_label=flabel,
                        source_type=etype,
                        predicate="calls",
                        target_label=target_lbl,
                        target_type="function",
                        file_path=rel_path,
                        line_start=l1,
                        line_end=l2,
                        confidence=0.91 if callee in defined_map else 0.72,
                        tier="EXTRACTED" if callee in defined_map else "INFERRED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 180),
                    )
                )
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=l1,
                    end_line=l2,
                    symbol_name=flabel,
                    chunk_kind="code",
                    language="go",
                    text=slice_lines(raw_lines, l1, l2),
                )
            )

        if test_file:
            for pkg in sorted(seen_imports)[:10]:
                if "/" in pkg:
                    result.relations.append(
                        ParsedRelation(
                            source_label=pkg,
                            source_type="module",
                            predicate="tested_by",
                            target_label=rel_path,
                            target_type="file",
                            file_path=rel_path,
                            line_start=1,
                            line_end=min(len(raw_lines), 10),
                            confidence=0.84,
                            tier="INFERRED",
                            parser=self.name,
                            excerpt=f"Go test {rel_path} imports {pkg}",
                        )
                    )

        return result
