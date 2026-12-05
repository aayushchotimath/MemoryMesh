"""Java structural parser (package, imports, classes/interfaces, extends/implements, methods, endpoints, calls)."""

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

IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([A-Za-z0-9_.*]+)\s*;", re.M)
CLASS_RE = re.compile(
    r"^\s*(?:(?:public|protected|private|abstract|final|static)\s+)*"
    r"(class|interface|enum)\s+([A-Za-z_]\w*)(?:<[^>\n{]+>)?"
    r"(?:\s+extends\s+([A-Za-z0-9_.<>\s,]+?))?(?:\s+implements\s+([A-Za-z0-9_.<>\s,]+?))?\s*\{",
    re.M,
)
METHOD_RE = re.compile(
    r"^\s{2,10}(?:(?:public|protected|private|static|final|synchronized|abstract|default)\s+)+"
    r"(?:<[^>\n]+>\s+)?[A-Za-z_][\w.<>\[\]?,\s]{0,50}\s+([A-Za-z_]\w*)\s*\([^)\n]*\)\s*(?:throws\s+[^{\n]+)?\{",
    re.M,
)
ENDPOINT_RE = re.compile(
    r'@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping|Path)\s*\(\s*(?:value\s*=\s*)?"([^"]+)"',
)


class JavaParser(LanguageParser):
    name = "java-lexical"
    languages = ("java",)

    def parse(self, rel_path: str, source: str, language: str) -> FileParseResult:
        result = FileParseResult(file_path=rel_path, language="java", parser=self.name)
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
                    language="java",
                    text=slice_lines(raw_lines, 1, head_end),
                )
            )

        seen_imports: set[str] = set()
        for m in IMPORT_RE.finditer(source):
            imp = m.group(1).strip()
            if imp in seen_imports:
                continue
            seen_imports.add(imp)
            ln = source.count("\n", 0, m.start()) + 1
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="imports",
                    target_label=imp,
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

        for m in ENDPOINT_RE.finditer(source):
            ann, path = m.groups()
            ln = source.count("\n", 0, m.start()) + 1
            verb = ann.replace("Mapping", "").upper()
            if verb == "REQUEST" or verb == "PATH":
                verb = "ROUTE"
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="defines",
                    target_label=f"{verb} {path}",
                    target_type="api_endpoint",
                    file_path=rel_path,
                    line_start=ln,
                    line_end=ln,
                    confidence=0.93,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, ln, ln, 200),
                )
            )

        clean = strip_c_comments_and_strings(source, backticks=False)
        clean_lines = clean.splitlines()
        class_ranges: list[tuple[int, int, str]] = []

        for m in CLASS_RE.finditer(clean):
            kind_kw, cname, ext_cls, impl_list = m.groups()
            l1 = clean.count("\n", 0, m.start()) + 1
            l2 = brace_block_end_line(clean, m.end() - 1, min(len(raw_lines), l1 + 50))
            sym_lbl = f"{rel_path}::{cname}"
            result.symbols.append(
                ParsedSymbol(
                    label=sym_lbl,
                    entity_type="class",
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    signature=f"{kind_kw} {cname}",
                    is_exported="public" in m.group(0),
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
            if ext_cls:
                for base in ext_cls.split(","):
                    b = base.split("<", 1)[0].strip()
                    if b:
                        result.relations.append(
                            ParsedRelation(
                                source_label=sym_lbl,
                                source_type="class",
                                predicate="inherits",
                                target_label=b,
                                target_type="class",
                                file_path=rel_path,
                                line_start=l1,
                                line_end=l1,
                                confidence=0.96,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, l1, l1, 200),
                            )
                        )
            if impl_list:
                for raw_i in impl_list.split(","):
                    iface = raw_i.split("<", 1)[0].strip()
                    if iface:
                        result.relations.append(
                            ParsedRelation(
                                source_label=sym_lbl,
                                source_type="class",
                                predicate="implements",
                                target_label=iface,
                                target_type="class",
                                file_path=rel_path,
                                line_start=l1,
                                line_end=l1,
                                confidence=0.95,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, l1, l1, 200),
                            )
                        )
            class_ranges.append((l1, l2, sym_lbl))

        defined_methods: dict[str, str] = {}
        method_blocks: list[tuple[str, str, int, int]] = []
        for m in METHOD_RE.finditer(clean):
            mname = m.group(1)
            l1 = clean.count("\n", 0, m.start()) + 1
            owner = next((cls for c1, c2, cls in class_ranges if c1 < l1 <= c2), None)
            if not owner:
                continue
            l2 = brace_block_end_line(clean, m.end() - 1, min(len(raw_lines), l1 + 30))
            mlabel = f"{owner}.{mname}"
            defined_methods[mname] = mlabel
            method_blocks.append((mlabel, owner, l1, l2))

        for mlabel, owner, l1, l2 in method_blocks:
            short = mlabel.rsplit(".", 1)[-1]
            result.symbols.append(
                ParsedSymbol(
                    label=mlabel,
                    entity_type="method",
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    signature=f"{short}(...)",
                    is_exported=True,
                    is_test=test_file,
                )
            )
            result.relations.append(
                ParsedRelation(
                    source_label=owner,
                    source_type="class",
                    predicate="defines",
                    target_label=mlabel,
                    target_type="method",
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
                target_lbl = defined_methods.get(callee, callee)
                result.relations.append(
                    ParsedRelation(
                        source_label=mlabel,
                        source_type="method",
                        predicate="calls",
                        target_label=target_lbl,
                        target_type="function",
                        file_path=rel_path,
                        line_start=l1,
                        line_end=l2,
                        confidence=0.90 if callee in defined_methods else 0.70,
                        tier="EXTRACTED" if callee in defined_methods else "INFERRED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 180),
                    )
                )
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=l1,
                    end_line=l2,
                    symbol_name=mlabel,
                    chunk_kind="code",
                    language="java",
                    text=slice_lines(raw_lines, l1, l2),
                )
            )

        return result
