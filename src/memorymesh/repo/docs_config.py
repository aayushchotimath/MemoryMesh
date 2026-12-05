"""Documentation, dependency manifest, and configuration analyzer."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

from .parsers.base import FileParseResult, ParsedChunk, ParsedRelation, ParsedSymbol

BACKTICK_RE = re.compile(r"`([A-Za-z0-9_./:-]{3,90})`")
ENV_ASSIGN_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]{1,64})\s*=", re.M)


def analyze_manifest_or_config(
    rel_path: str,
    text: str,
    repo_label: str,
) -> FileParseResult:
    """Extract deterministic dependencies, services, and config facts with line provenance."""

    lower_name = Path(rel_path).name.lower()
    lower_rel = rel_path.lower()
    result = FileParseResult(file_path=rel_path, language="config", parser="manifest-config-analyzer")
    lines = text.splitlines()

    if lines:
        result.chunks.append(
            ParsedChunk(
                file_path=rel_path,
                start_line=1,
                end_line=min(len(lines), 120),
                symbol_name=rel_path,
                chunk_kind="config",
                language="config",
                text="\n".join(lines[:120])[:2400],
            )
        )

    pkg_subject = repo_label if "/" not in rel_path else rel_path.rsplit("/", 1)[0]
    pkg_type = "repository" if "/" not in rel_path else "package"

    def _add_dep(dep_name: str, line_no: int = 1, excerpt: str = "") -> None:
        clean = re.split(r"[<>=!~;\[\s,@]", dep_name.strip(), maxsplit=1)[0].strip()
        if not clean or clean.startswith(("-", "#")):
            return
        result.relations.append(
            ParsedRelation(
                source_label=pkg_subject,
                source_type=pkg_type,
                predicate="depends_on",
                target_label=clean,
                target_type="dependency",
                file_path=rel_path,
                line_start=line_no,
                line_end=line_no,
                confidence=0.96,
                tier="EXTRACTED",
                parser=result.parser,
                excerpt=(excerpt or f"Depends on {clean}")[:220],
            )
        )

    if lower_name == "pyproject.toml":
        try:
            data = tomllib.loads(text)
            proj = data.get("project") or {}
            if proj.get("name"):
                pkg_subject = str(proj["name"])
                result.symbols.append(
                    ParsedSymbol(label=pkg_subject, entity_type="package", file_path=rel_path, line_start=1, line_end=min(len(lines), 40))
                )
            for dep in (proj.get("dependencies") or [])[:40]:
                ln = next((i + 1 for i, l in enumerate(lines) if str(dep).split(" ")[0][:16] in l), 1)
                _add_dep(str(dep), ln, str(dep))
            poetry_deps = ((data.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
            for dep_name in list(poetry_deps.keys())[:40]:
                if dep_name.lower() != "python":
                    _add_dep(str(dep_name), 1, f"poetry dependency {dep_name}")
        except Exception as exc:
            result.parse_error = f"pyproject parse error: {exc}"

    elif lower_name.startswith("requirements") and lower_name.endswith(".txt"):
        for idx, line in enumerate(lines, start=1):
            stripped = line.split("#", 1)[0].strip()
            if not stripped or stripped.startswith(("-r", "--")):
                continue
            _add_dep(stripped, idx, stripped)

    elif lower_name == "package.json":
        try:
            data = json.loads(text)
            if data.get("name"):
                pkg_subject = str(data["name"])
                result.symbols.append(
                    ParsedSymbol(label=pkg_subject, entity_type="package", file_path=rel_path, line_start=1, line_end=min(len(lines), 40))
                )
            for section_key in ("dependencies", "devDependencies", "peerDependencies"):
                deps = data.get(section_key) or {}
                if isinstance(deps, dict):
                    for dep_name, ver in list(deps.items())[:50]:
                        ln = next((i + 1 for i, l in enumerate(lines) if f'"{dep_name}"' in l), 1)
                        _add_dep(dep_name, ln, f"{section_key}: {dep_name}@{ver}")
        except Exception as exc:
            result.parse_error = f"package.json parse error: {exc}"

    elif lower_name == "go.mod":
        for idx, line in enumerate(lines, start=1):
            s = line.strip()
            if s.startswith("module "):
                pkg_subject = s.split(None, 1)[1].strip()
                result.symbols.append(ParsedSymbol(label=pkg_subject, entity_type="package", file_path=rel_path, line_start=idx, line_end=idx))
            m = re.match(r"^(?:require\s+)?([a-zA-Z0-9.\-/_]+)\s+v[0-9]", s)
            if m:
                _add_dep(m.group(1), idx, s)

    elif lower_name == "cargo.toml":
        try:
            data = tomllib.loads(text)
            for dep in list((data.get("dependencies") or {}).keys())[:40]:
                _add_dep(str(dep), 1, f"Cargo dependency {dep}")
        except Exception:
            pass

    elif lower_name == "pom.xml":
        for idx, m in enumerate(re.finditer(r"<artifactId>([^<]+)</artifactId>", text)):
            if idx == 0:
                continue
            dep = m.group(1).strip()
            ln = text.count("\n", 0, m.start()) + 1
            _add_dep(dep, ln, f"Maven artifact {dep}")

    elif lower_name.startswith("docker-compose") and lower_name.endswith((".yml", ".yaml")):
        try:
            data = yaml.safe_load(text) or {}
            services = data.get("services") or {}
            if isinstance(services, dict):
                for svc_name in services:
                    ln = next((i + 1 for i, l in enumerate(lines) if f"{svc_name}:" in l), 1)
                    result.symbols.append(ParsedSymbol(label=str(svc_name), entity_type="service", file_path=rel_path, line_start=ln, line_end=ln))
                    result.relations.append(
                        ParsedRelation(
                            source_label=str(svc_name),
                            source_type="service",
                            predicate="configured_by",
                            target_label=rel_path,
                            target_type="configuration",
                            file_path=rel_path,
                            line_start=ln,
                            line_end=ln,
                            confidence=0.95,
                            tier="EXTRACTED",
                            parser=result.parser,
                            excerpt=f"Docker Compose service {svc_name}",
                        )
                    )
        except Exception as exc:
            result.parse_error = f"docker-compose parse error: {exc}"

    elif lower_name.startswith("dockerfile"):
        result.relations.append(
            ParsedRelation(
                source_label=pkg_subject,
                source_type=pkg_type,
                predicate="configured_by",
                target_label=rel_path,
                target_type="configuration",
                file_path=rel_path,
                line_start=1,
                line_end=min(len(lines), 20),
                confidence=0.94,
                tier="EXTRACTED",
                parser=result.parser,
                excerpt=lines[0][:180] if lines else "Dockerfile",
            )
        )

    elif lower_rel.startswith(".github/workflows/") and lower_name.endswith((".yml", ".yaml")):
        result.relations.append(
            ParsedRelation(
                source_label=repo_label,
                source_type="repository",
                predicate="configured_by",
                target_label=rel_path,
                target_type="configuration",
                file_path=rel_path,
                line_start=1,
                line_end=min(len(lines), 30),
                confidence=0.95,
                tier="EXTRACTED",
                parser=result.parser,
                excerpt=f"CI workflow {rel_path}",
            )
        )

    elif lower_name.startswith(".env"):
        for m in ENV_ASSIGN_RE.finditer(text):
            key = m.group(1)
            ln = text.count("\n", 0, m.start()) + 1
            result.relations.append(
                ParsedRelation(
                    source_label=repo_label,
                    source_type="repository",
                    predicate="configured_by",
                    target_label=f"env:{key}",
                    target_type="configuration",
                    file_path=rel_path,
                    line_start=ln,
                    line_end=ln,
                    confidence=0.95,
                    tier="EXTRACTED",
                    parser=result.parser,
                    excerpt=f"Environment variable {key}",
                )
            )

    elif "openapi" in lower_name or "swagger" in lower_name:
        try:
            spec: Any = json.loads(text) if lower_name.endswith(".json") else yaml.safe_load(text)
            if isinstance(spec, dict) and isinstance(spec.get("paths"), dict):
                for route_path, methods in list(spec["paths"].items())[:40]:
                    ln = next((i + 1 for i, l in enumerate(lines) if str(route_path) in l), 1)
                    if isinstance(methods, dict):
                        for verb in methods:
                            if verb.lower() in {"get", "post", "put", "delete", "patch"}:
                                result.relations.append(
                                    ParsedRelation(
                                        source_label=rel_path,
                                        source_type="configuration",
                                        predicate="defines",
                                        target_label=f"{verb.upper()} {route_path}",
                                        target_type="api_endpoint",
                                        file_path=rel_path,
                                        line_start=ln,
                                        line_end=ln,
                                        confidence=0.96,
                                        tier="EXTRACTED",
                                        parser=result.parser,
                                        excerpt=f"OpenAPI {verb.upper()} {route_path}",
                                    )
                                )
        except Exception:
            pass

    return result


def analyze_markdown_doc(
    rel_path: str,
    text: str,
    known_symbols_map: dict[str, tuple[str, str]],
) -> FileParseResult:
    """Split markdown/ADR docs into heading chunks and link documented symbols safely.

    Documentation mentions emit ``DOCUMENTED_BY`` links (never ``CALLS``).
    """

    result = FileParseResult(file_path=rel_path, language="markdown", parser="markdown-doc-analyzer")
    lines = text.splitlines()
    if not lines:
        return result

    section_title = Path(rel_path).name
    sec_start = 1
    sec_lines: list[str] = []

    def _flush(end_line: int) -> None:
        nonlocal sec_lines
        body = "\n".join(sec_lines).strip()
        if body:
            result.chunks.append(
                ParsedChunk(
                    file_path=rel_path,
                    start_line=sec_start,
                    end_line=end_line,
                    symbol_name=f"{rel_path}#{section_title[:60]}",
                    chunk_kind="doc",
                    language="markdown",
                    text=body[:2400],
                )
            )
        sec_lines = []

    for idx, line in enumerate(lines, start=1):
        if line.lstrip().startswith("#") and sec_lines:
            _flush(idx - 1)
            section_title = line.lstrip("# ").strip() or Path(rel_path).name
            sec_start = idx
        sec_lines.append(line)
        if len("\n".join(sec_lines)) > 1800:
            _flush(idx)
            sec_start = idx + 1
    _flush(len(lines))

    # Connect backticked paths/symbols that genuinely exist in the parsed code/config index
    linked: set[tuple[str, str]] = set()
    for idx, line in enumerate(lines, start=1):
        for m in BACKTICK_RE.finditer(line):
            token = m.group(1).strip()
            hit = known_symbols_map.get(token) or known_symbols_map.get(token.lower())
            if not hit:
                continue
            target_label, target_type = hit
            if (target_label, target_type) in linked:
                continue
            linked.add((target_label, target_type))
            result.relations.append(
                ParsedRelation(
                    source_label=target_label,
                    source_type=target_type,
                    predicate="documented_by",
                    target_label=rel_path,
                    target_type="documentation",
                    file_path=rel_path,
                    line_start=idx,
                    line_end=idx,
                    confidence=0.82,
                    tier="INFERRED",
                    parser=result.parser,
                    excerpt=line.strip()[:220],
                )
            )
            if len(linked) >= 25:
                break
        if len(linked) >= 25:
            break

    return result
