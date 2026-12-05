"""JavaScript and TypeScript structural parser (ES/CJS imports, classes, interfaces, methods, functions, calls, routes)."""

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

IMPORT_FROM_RE = re.compile(
    r"^\s*(?:import|export)\s+(?:type\s+)?(?:[\s\S]{1,220}?\s+from\s+)?['\"]([^'\"]+)['\"]",
    re.M,
)
REQUIRE_RE = re.compile(r"\brequire\(\s*['\"]([^'\"]+)['\"]\s*\)")
CLASS_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?(class|interface)\s+([A-Za-z_$][\w$]*)"
    r"(?:<[^>\n{]+>)?(?:\s+extends\s+([A-Za-z_$][\w$.<>]*))?(?:\s+implements\s+([A-Za-z0-9_$,.<>\s]+))?\s*\{",
    re.M,
)
FN_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(",
    re.M,
)
ARROW_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{",
    re.M,
)
METHOD_RE = re.compile(
    r"^\s{2,8}(?:(?:public|private|protected|static|readonly|async|override|get|set)\s+)*"
    r"([A-Za-z_$][\w$]*)\s*(?:<[^>\n(]+>)?\([^)\n]*\)\s*(?::[^{\n;]+)?\{",
    re.M,
)
ROUTE_RE = re.compile(
    r"\.(get|post|put|delete|patch|use)\(\s*['\"](/[^'\"]{1,100})['\"]",
    re.I,
)
ENV_RE = re.compile(r"\bprocess\.env\.([A-Z][A-Z0-9_]{1,64})\b")


class JsTsParser(LanguageParser):
    name = "jsts-lexical"
    languages = ("javascript", "typescript")

    def parse(self, rel_path: str, source: str, language: str) -> FileParseResult:
        result = FileParseResult(file_path=rel_path, language=language, parser=self.name)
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
                    language=language,
                    text=slice_lines(raw_lines, 1, head_end),
                )
            )

        # Imports must be matched on raw source before string stripping
        seen_imports: set[str] = set()
        for pat in (IMPORT_FROM_RE, REQUIRE_RE):
            for m in pat.finditer(source):
                mod = m.group(1).strip()
                if not mod or mod in seen_imports:
                    continue
                seen_imports.add(mod)
                line_no = source.count("\n", 0, m.start()) + 1
                result.relations.append(
                    ParsedRelation(
                        source_label=rel_path,
                        source_type="file",
                        predicate="imports",
                        target_label=mod,
                        target_type="module",
                        file_path=rel_path,
                        line_start=line_no,
                        line_end=line_no,
                        confidence=0.96,
                        tier="EXTRACTED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, line_no, line_no, 220),
                    )
                )

        # Routes & process.env from raw source
        for m in ROUTE_RE.finditer(source):
            line_no = source.count("\n", 0, m.start()) + 1
            ep = f"{m.group(1).upper()} {m.group(2)}"
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="defines",
                    target_label=ep,
                    target_type="api_endpoint",
                    file_path=rel_path,
                    line_start=line_no,
                    line_end=line_no,
                    confidence=0.92,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, line_no, line_no, 180),
                )
            )
        seen_env: set[str] = set()
        for m in ENV_RE.finditer(source):
            key = m.group(1)
            if key in seen_env:
                continue
            seen_env.add(key)
            line_no = source.count("\n", 0, m.start()) + 1
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="configured_by",
                    target_label=f"env:{key}",
                    target_type="configuration",
                    file_path=rel_path,
                    line_start=line_no,
                    line_end=line_no,
                    confidence=0.93,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, line_no, line_no, 180),
                )
            )

        clean = strip_c_comments_and_strings(source, backticks=True)
        clean_lines = clean.splitlines()
        class_ranges: list[tuple[int, int, str]] = []

        for m in CLASS_RE.finditer(clean):
            kind_kw, cname, ext_base, impl_list = m.groups()
            line_start = clean.count("\n", 0, m.start()) + 1
            brace_pos = m.end() - 1
            line_end = brace_block_end_line(clean, brace_pos, min(len(raw_lines), line_start + 40))
            sym_label = f"{rel_path}::{cname}"
            is_exp = "export" in m.group(0)
            result.symbols.append(
                ParsedSymbol(
                    label=sym_label,
                    entity_type="class",
                    file_path=rel_path,
                    line_start=line_start,
                    line_end=line_end,
                    signature=f"{kind_kw} {cname}",
                    is_exported=is_exp,
                    is_test=test_file,
                )
            )
            result.relations.append(
                ParsedRelation(
                    source_label=rel_path,
                    source_type="file",
                    predicate="defines",
                    target_label=sym_label,
                    target_type="class",
                    file_path=rel_path,
                    line_start=line_start,
                    line_end=line_end,
                    confidence=0.97,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, line_start, min(line_end, line_start + 2), 200),
                )
            )
            if ext_base:
                base_clean = ext_base.split("<", 1)[0].strip()
                if base_clean:
                    result.relations.append(
                        ParsedRelation(
                            source_label=sym_label,
                            source_type="class",
                            predicate="inherits",
                            target_label=base_clean,
                            target_type="class",
                            file_path=rel_path,
                            line_start=line_start,
                            line_end=line_start,
                            confidence=0.95,
                            tier="EXTRACTED",
                            parser=self.name,
                            excerpt=slice_lines(raw_lines, line_start, line_start, 200),
                        )
                    )
            if impl_list:
                for raw_iface in impl_list.split(","):
                    iface = raw_iface.split("<", 1)[0].strip()
                    if iface:
                        result.relations.append(
                            ParsedRelation(
                                source_label=sym_label,
                                source_type="class",
                                predicate="implements",
                                target_label=iface,
                                target_type="class",
                                file_path=rel_path,
                                line_start=line_start,
                                line_end=line_start,
                                confidence=0.94,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, line_start, line_start, 200),
                            )
                        )
            class_ranges.append((line_start, line_end, sym_label))

        defined_short: dict[str, str] = {}
        pending_blocks: list[tuple[str, str, int, int, str]] = []

        for m in METHOD_RE.finditer(clean):
            mname = m.group(1)
            if mname in {"if", "for", "while", "switch", "catch", "constructor"}:
                continue
            line_start = clean.count("\n", 0, m.start()) + 1
            owner = next((cls for l1, l2, cls in class_ranges if l1 < line_start <= l2), None)
            if not owner:
                continue
            line_end = brace_block_end_line(clean, m.end() - 1, min(len(raw_lines), line_start + 20))
            mlabel = f"{owner}.{mname}"
            defined_short[mname] = mlabel
            pending_blocks.append((mlabel, "method", line_start, line_end, owner))

        for pat in (FN_RE, ARROW_RE):
            for m in pat.finditer(clean):
                fname = m.group(1)
                line_start = clean.count("\n", 0, m.start()) + 1
                if any(l1 < line_start < l2 for l1, l2, _ in class_ranges):
                    continue
                brace_idx = source.find("{", m.start())
                clean_brace_idx = clean.find("{", m.start())
                line_end = (
                    brace_block_end_line(clean, clean_brace_idx, min(len(raw_lines), line_start + 25))
                    if clean_brace_idx != -1
                    else line_start
                )
                flabel = f"{rel_path}::{fname}"
                defined_short[fname] = flabel
                pending_blocks.append((flabel, "function", line_start, line_end, rel_path))

        for sym_label, etype, l1, l2, parent_lbl in pending_blocks:
            parent_type = "class" if etype == "method" else "file"
            result.symbols.append(
                ParsedSymbol(
                    label=sym_label,
                    entity_type=etype,
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    signature=sym_label.rsplit("::", 1)[-1],
                    is_exported=True,
                    is_test=test_file,
                )
            )
            result.relations.append(
                ParsedRelation(
                    source_label=parent_lbl,
                    source_type=parent_type,
                    predicate="defines",
                    target_label=sym_label,
                    target_type=etype,
                    file_path=rel_path,
                    line_start=l1,
                    line_end=l2,
                    confidence=0.96,
                    tier="EXTRACTED",
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 180),
                )
            )
            body_clean = "\n".join(clean_lines[max(0, l1 - 1) : l2])
            short_self = sym_label.rsplit("::", 1)[-1].rsplit(".", 1)[-1]
            for callee in extract_calls_from_slice(body_clean, skip_names={short_self})[:14]:
                target_lbl = defined_short.get(callee, callee)
                tier = "EXTRACTED" if callee in defined_short else "INFERRED"
                conf = 0.90 if callee in defined_short else 0.70
                result.relations.append(
                    ParsedRelation(
                        source_label=sym_label,
                        source_type=etype,
                        predicate="calls",
                        target_label=target_lbl,
                        target_type="function",
                        file_path=rel_path,
                        line_start=l1,
                        line_end=l2,
                        confidence=conf,
                        tier=tier,
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, l1, min(l2, l1 + 2), 180),
                    )
                )
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=l1,
                    end_line=l2,
                    symbol_name=sym_label,
                    chunk_kind="code",
                    language=language,
                    text=slice_lines(raw_lines, l1, l2),
                )
            )

        if test_file:
            for imp in sorted(seen_imports)[:12]:
                if imp.startswith("."):
                    result.relations.append(
                        ParsedRelation(
                            source_label=imp,
                            source_type="module",
                            predicate="tested_by",
                            target_label=rel_path,
                            target_type="file",
                            file_path=rel_path,
                            line_start=1,
                            line_end=min(len(raw_lines), 10),
                            confidence=0.85,
                            tier="INFERRED",
                            parser=self.name,
                            excerpt=f"Test spec {rel_path} imports {imp}",
                        )
                    )

        return result
