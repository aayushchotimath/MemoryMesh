"""Python structural parser built on stdlib ``ast``."""

from __future__ import annotations

import ast
import re

from .base import (
    CALL_BLACKLIST,
    FileParseResult,
    LanguageParser,
    ParsedChunk,
    ParsedRelation,
    ParsedSymbol,
    is_test_path,
    slice_lines,
)

ROUTE_DECORATORS = {"get", "post", "put", "delete", "patch", "route", "api_view"}
URL_CALLS = {"path", "re_path", "url"}
ENV_CALLS = {"getenv", "get"}


def _attr_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _attr_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return None


class PythonASTParser(LanguageParser):
    name = "python-ast"
    languages = ("python",)

    def parse(self, rel_path: str, source: str, language: str) -> FileParseResult:
        result = FileParseResult(file_path=rel_path, language="python", parser=self.name)
        raw_lines = source.splitlines()
        test_file = is_test_path(rel_path)

        try:
            tree = ast.parse(source, filename=rel_path)
        except SyntaxError as exc:
            result.parse_error = f"SyntaxError line {exc.lineno}: {exc.msg}"
            return result

        # Collect imported aliases for resolved CALLS
        imported_aliases: dict[str, str] = {}
        local_defs: dict[str, str] = {}

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                local_defs[node.name] = f"{rel_path}::{node.name}"
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                local_defs[node.name] = f"{rel_path}::{node.name}"

        # Top-level module overview chunk (first ~50 lines)
        if raw_lines:
            end_head = min(len(raw_lines), 50)
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=1,
                    end_line=end_head,
                    symbol_name=rel_path,
                    chunk_kind="code",
                    language="python",
                    text=slice_lines(raw_lines, 1, end_head),
                )
            )

        for node in tree.body:
            lineno = getattr(node, "lineno", 1)
            end_lineno = getattr(node, "end_lineno", lineno) or lineno

            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = alias.name
                    asname = alias.asname or target.split(".")[0]
                    imported_aliases[asname] = target
                    result.relations.append(
                        ParsedRelation(
                            source_label=rel_path,
                            source_type="file",
                            predicate="imports",
                            target_label=target,
                            target_type="module",
                            file_path=rel_path,
                            line_start=lineno,
                            line_end=end_lineno,
                            confidence=0.98,
                            tier="EXTRACTED",
                            parser=self.name,
                            excerpt=slice_lines(raw_lines, lineno, end_lineno, 240),
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ("." * node.level)
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    asname = alias.asname or alias.name
                    fq = f"{mod}.{alias.name}" if mod and not mod.endswith(".") else f"{mod}{alias.name}"
                    imported_aliases[asname] = fq
                if mod:
                    result.relations.append(
                        ParsedRelation(
                            source_label=rel_path,
                            source_type="file",
                            predicate="imports",
                            target_label=mod,
                            target_type="module",
                            file_path=rel_path,
                            line_start=lineno,
                            line_end=end_lineno,
                            confidence=0.98,
                            tier="EXTRACTED",
                            parser=self.name,
                            excerpt=slice_lines(raw_lines, lineno, end_lineno, 240),
                        )
                    )
            elif isinstance(node, ast.ClassDef):
                cls_label = f"{rel_path}::{node.name}"
                result.symbols.append(
                    ParsedSymbol(
                        label=cls_label,
                        entity_type="class",
                        file_path=rel_path,
                        line_start=lineno,
                        line_end=end_lineno,
                        signature=f"class {node.name}",
                        is_exported=not node.name.startswith("_"),
                        is_test=test_file,
                    )
                )
                result.relations.append(
                    ParsedRelation(
                        source_label=rel_path,
                        source_type="file",
                        predicate="defines",
                        target_label=cls_label,
                        target_type="class",
                        file_path=rel_path,
                        line_start=lineno,
                        line_end=end_lineno,
                        confidence=0.99,
                        tier="EXTRACTED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, lineno, min(end_lineno, lineno + 3), 240),
                    )
                )
                for base in node.bases:
                    bname = _attr_name(base)
                    if bname:
                        resolved_base = imported_aliases.get(bname.split(".")[0], bname)
                        result.relations.append(
                            ParsedRelation(
                                source_label=cls_label,
                                source_type="class",
                                predicate="inherits",
                                target_label=resolved_base,
                                target_type="class",
                                file_path=rel_path,
                                line_start=lineno,
                                line_end=lineno,
                                confidence=0.95,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, lineno, lineno, 200),
                            )
                        )
                method_names: dict[str, str] = {}
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        method_names[sub.name] = f"{cls_label}.{sub.name}"

                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        ml1 = sub.lineno
                        ml2 = getattr(sub, "end_lineno", ml1) or ml1
                        mlabel = f"{cls_label}.{sub.name}"
                        result.symbols.append(
                            ParsedSymbol(
                                label=mlabel,
                                entity_type="method",
                                file_path=rel_path,
                                line_start=ml1,
                                line_end=ml2,
                                signature=f"def {sub.name}(...)",
                                is_exported=not sub.name.startswith("_"),
                                is_test=test_file,
                            )
                        )
                        result.relations.append(
                            ParsedRelation(
                                source_label=cls_label,
                                source_type="class",
                                predicate="defines",
                                target_label=mlabel,
                                target_type="method",
                                file_path=rel_path,
                                line_start=ml1,
                                line_end=ml2,
                                confidence=0.99,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, ml1, min(ml2, ml1 + 2), 200),
                            )
                        )
                        self._extract_body_relations(
                            sub, mlabel, "method", rel_path, raw_lines,
                            imported_aliases, {**local_defs, **method_names}, cls_label, result,
                        )
                        result.chunks.append(
                            ParsedChunk(
                                file_path=rel_path,
                                start_line=ml1,
                                end_line=ml2,
                                symbol_name=mlabel,
                                chunk_kind="code",
                                language="python",
                                text=slice_lines(raw_lines, ml1, ml2),
                            )
                        )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_label = f"{rel_path}::{node.name}"
                result.symbols.append(
                    ParsedSymbol(
                        label=fn_label,
                        entity_type="function",
                        file_path=rel_path,
                        line_start=lineno,
                        line_end=end_lineno,
                        signature=f"def {node.name}(...)",
                        is_exported=not node.name.startswith("_"),
                        is_test=test_file,
                    )
                )
                result.relations.append(
                    ParsedRelation(
                        source_label=rel_path,
                        source_type="file",
                        predicate="defines",
                        target_label=fn_label,
                        target_type="function",
                        file_path=rel_path,
                        line_start=lineno,
                        line_end=end_lineno,
                        confidence=0.99,
                        tier="EXTRACTED",
                        parser=self.name,
                        excerpt=slice_lines(raw_lines, lineno, min(end_lineno, lineno + 2), 200),
                    )
                )
                self._extract_body_relations(
                    node, fn_label, "function", rel_path, raw_lines,
                    imported_aliases, local_defs, None, result,
                )
                result.chunks.append(
                    ParsedChunk(
                        file_path=rel_path,
                        start_line=lineno,
                        end_line=end_lineno,
                        symbol_name=fn_label,
                        chunk_kind="code",
                        language="python",
                        text=slice_lines(raw_lines, lineno, end_lineno),
                    )
                )

        # Detect top-level URL routing lists (e.g., Django urlpatterns = [path("users/", UserView)])
        for sub in ast.walk(tree):
            if isinstance(sub, ast.Call):
                cname = _attr_name(sub.func) or ""
                short = cname.rsplit(".", 1)[-1]
                if short in URL_CALLS and sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                    route_path = sub.args[0].value
                    if len(route_path) <= 120:
                        ep_label = f"ROUTE {route_path}"
                        result.relations.append(
                            ParsedRelation(
                                source_label=rel_path,
                                source_type="file",
                                predicate="defines",
                                target_label=ep_label,
                                target_type="api_endpoint",
                                file_path=rel_path,
                                line_start=sub.lineno,
                                line_end=getattr(sub, "end_lineno", sub.lineno) or sub.lineno,
                                confidence=0.92,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, sub.lineno, sub.lineno, 200),
                            )
                        )
                elif (short == "getenv" or (short in ENV_CALLS and "environ" in cname)) and sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                    env_key = sub.args[0].value
                    if re.match(r"^[A-Z][A-Z0-9_]{1,64}$", env_key):
                        result.relations.append(
                            ParsedRelation(
                                source_label=rel_path,
                                source_type="file",
                                predicate="configured_by",
                                target_label=f"env:{env_key}",
                                target_type="configuration",
                                file_path=rel_path,
                                line_start=sub.lineno,
                                line_end=sub.lineno,
                                confidence=0.94,
                                tier="EXTRACTED",
                                parser=self.name,
                                excerpt=slice_lines(raw_lines, sub.lineno, sub.lineno, 180),
                            )
                        )

        # In test files, link imported repository modules via TESTED_BY
        if test_file:
            seen_targets: set[str] = set()
            for rel in list(result.relations):
                if rel.predicate == "imports" and rel.target_label not in seen_targets:
                    seen_targets.add(rel.target_label)
                    result.relations.append(
                        ParsedRelation(
                            source_label=rel.target_label,
                            source_type="module",
                            predicate="tested_by",
                            target_label=rel_path,
                            target_type="file",
                            file_path=rel_path,
                            line_start=rel.line_start,
                            line_end=rel.line_end,
                            confidence=0.86,
                            tier="INFERRED",
                            parser=self.name,
                            excerpt=f"Test file {rel_path} imports {rel.target_label}",
                        )
                    )

        return result

    def _extract_body_relations(
        self,
        fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
        caller_label: str,
        caller_type: str,
        rel_path: str,
        raw_lines: list[str],
        imported_aliases: dict[str, str],
        local_defs: dict[str, str],
        cls_label: str | None,
        result: FileParseResult,
    ) -> None:
        # API decorators (@app.get("/items"), @router.post("/login"))
        for dec in fn_node.decorator_list:
            if isinstance(dec, ast.Call):
                dname = _attr_name(dec.func) or ""
                short = dname.rsplit(".", 1)[-1].lower()
                if short in ROUTE_DECORATORS and dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                    ep = f"{short.upper()} {dec.args[0].value}"
                    result.relations.append(
                        ParsedRelation(
                            source_label=caller_label,
                            source_type=caller_type,
                            predicate="defines",
                            target_label=ep,
                            target_type="api_endpoint",
                            file_path=rel_path,
                            line_start=dec.lineno,
                            line_end=fn_node.lineno,
                            confidence=0.95,
                            tier="EXTRACTED",
                            parser=self.name,
                            excerpt=slice_lines(raw_lines, dec.lineno, fn_node.lineno, 200),
                        )
                    )

        seen_calls: set[str] = set()
        for sub in ast.walk(fn_node):
            if not isinstance(sub, ast.Call):
                continue
            cname = _attr_name(sub.func)
            if not cname:
                continue
            parts = cname.split(".")
            if len(parts) == 1:
                base = parts[0]
                if base in CALL_BLACKLIST or base.startswith("_"):
                    continue
                if base in local_defs:
                    target_lbl = local_defs[base]
                    conf, tier = 0.96, "EXTRACTED"
                elif base in imported_aliases:
                    target_lbl = imported_aliases[base]
                    conf, tier = 0.93, "EXTRACTED"
                else:
                    target_lbl = base
                    conf, tier = 0.72, "INFERRED"
            elif parts[0] == "self" and cls_label:
                method = parts[-1]
                if method in local_defs:
                    target_lbl = local_defs[method]
                    conf, tier = 0.95, "EXTRACTED"
                else:
                    target_lbl = f"{cls_label}.{method}"
                    conf, tier = 0.80, "INFERRED"
            elif parts[0] in imported_aliases:
                target_lbl = f"{imported_aliases[parts[0]]}.{'.'.join(parts[1:])}"
                conf, tier = 0.90, "EXTRACTED"
            else:
                target_lbl = parts[-1]
                if target_lbl in CALL_BLACKLIST:
                    continue
                conf, tier = 0.68, "INFERRED"

            if target_lbl == caller_label or target_lbl in seen_calls or len(seen_calls) >= 24:
                continue
            seen_calls.add(target_lbl)
            ttype = "method" if "." in target_lbl and "::" in target_lbl else "function"
            result.relations.append(
                ParsedRelation(
                    source_label=caller_label,
                    source_type=caller_type,
                    predicate="calls",
                    target_label=target_lbl,
                    target_type=ttype,
                    file_path=rel_path,
                    line_start=sub.lineno,
                    line_end=getattr(sub, "end_lineno", sub.lineno) or sub.lineno,
                    confidence=conf,
                    tier=tier,
                    parser=self.name,
                    excerpt=slice_lines(raw_lines, sub.lineno, sub.lineno, 180),
                )
            )
