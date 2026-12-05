"""Repository preprocessing: language detection, .gitignore, binary/size guards, monorepo awareness."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_EXCLUDE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "bower_components",
    "vendor",
    "dist",
    "build",
    "out",
    "target",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    ".nuxt",
    "coverage",
    ".idea",
    ".vscode",
    "third_party",
    "testdata",
    "fixtures",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".svgz",
    ".pdf", ".zip", ".gz", ".tar", ".bz2", ".xz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".class", ".jar", ".war",
    ".pyc", ".pyo", ".o", ".a", ".lib", ".wasm", ".bin", ".dat",
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ".mp3", ".mp4", ".wav", ".ogg", ".mov", ".avi",
    ".sqlite", ".sqlite3", ".db", ".parquet", ".pt", ".pth", ".onnx", ".safetensors",
}

EXT_LANGUAGE = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".go": "go",
    ".java": "java",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".md": "markdown",
    ".rst": "rst",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".xml": "xml",
    ".sh": "shell",
    ".ps1": "powershell",
}

MANIFEST_FILENAMES = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "package.json",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "cargo.toml",
}

LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "pipfile.lock",
    "uv.lock",
    "go.sum",
}

SUPPORTED_CODE_LANGS = {"python", "javascript", "typescript", "go", "java"}


@dataclass
class PreprocessConfig:
    max_files: int = 4000
    max_file_bytes: int = 512_000
    include_paths: tuple[str, ...] = ()
    exclude_dirs: set[str] = field(default_factory=lambda: set(DEFAULT_EXCLUDE_DIRS))
    exclude_globs: tuple[str, ...] = ("*.min.js", "*.min.css", "*.map", "*.snap", "*.d.ts")
    respect_gitignore: bool = True
    include_tests: bool = True


@dataclass
class FileEntry:
    rel_path: str
    abs_path: Path
    language: str
    file_kind: str  # "code" | "doc" | "manifest" | "config"
    size_bytes: int
    content_hash: str
    priority: int = 1  # 0=manifest/readme/config, 1=src code, 2=docs/tests


@dataclass
class PreprocessResult:
    files_discovered: int
    files_selected: list[FileEntry]
    files_skipped: int
    skipped_reasons: dict[str, int]
    languages: dict[str, int]
    packages: list[str]
    directories: list[str]
    capped_by_limit: bool


def _load_gitignore(root: Path) -> list[str]:
    gi = root / ".gitignore"
    if not gi.exists():
        return []
    patterns: list[str] = []
    for line in gi.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("!"):
            continue
        patterns.append(s.lstrip("/"))
    return patterns


def _matches_gitignore(rel_path: str, name: str, patterns: list[str]) -> bool:
    for pat in patterns:
        clean = pat.rstrip("/")
        if "/" in clean:
            if fnmatch.fnmatch(rel_path, clean) or rel_path.startswith(clean + "/"):
                return True
        else:
            if fnmatch.fnmatch(name, clean) or clean in rel_path.split("/"):
                return True
    return False


def _is_binary(path: Path) -> bool:
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with open(path, "rb") as fh:
            sample = fh.read(4096)
        return b"\x00" in sample
    except OSError:
        return True


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _classify_file(rel_path: str, name: str, ext: str) -> tuple[str, str, int] | None:
    lower_name = name.lower()
    lower_rel = rel_path.lower()

    if lower_name in MANIFEST_FILENAMES or (
        lower_name.startswith("requirements") and ext == ".txt"
    ):
        lang = EXT_LANGUAGE.get(ext, "text")
        return lang, "manifest", 0

    if (
        lower_name.startswith("dockerfile")
        or lower_name.startswith("docker-compose")
        or lower_name.startswith(".env")
        or lower_rel.startswith(".github/workflows/")
        or lower_name in {"tsconfig.json", "openapi.yaml", "openapi.yml", "openapi.json", "swagger.json", "settings.py"}
    ):
        lang = EXT_LANGUAGE.get(ext, "config")
        if ext == ".py":
            return "python", "code", 0
        return lang, "config", 0

    lang = EXT_LANGUAGE.get(ext)
    if not lang:
        return None

    if lang == "markdown" or (lang == "rst" and ("readme" in lower_name or lower_rel.startswith("docs/"))):
        prio = 0 if "readme" in lower_name or "arch" in lower_name else 2
        return lang, "doc", prio

    if lang in SUPPORTED_CODE_LANGS:
        is_test = (
            "/tests/" in f"/{lower_rel}"
            or "/test/" in f"/{lower_rel}"
            or lower_name.startswith("test_")
            or lower_name.endswith(("_test.py", "_test.go", "test.java", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js"))
        )
        return lang, "code", (2 if is_test else 1)

    return lang, "other", 3


def preprocess_repository(
    repo_dir: Path,
    config: PreprocessConfig | None = None,
) -> PreprocessResult:
    """Walk ``repo_dir`` safely with exclusions, .gitignore, language detection, and size/count caps."""

    cfg = config or PreprocessConfig()
    gi_patterns = _load_gitignore(repo_dir) if cfg.respect_gitignore else []
    include_prefixes = tuple(p.strip("/").replace("\\", "/") for p in cfg.include_paths if p.strip())

    discovered = 0
    skipped: dict[str, int] = {}
    languages: dict[str, int] = {}
    packages: set[str] = set()
    directories: set[str] = set()
    candidates: list[FileEntry] = []

    def skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    for root, dirs, files in os.walk(repo_dir):
        rel_dir = Path(root).relative_to(repo_dir).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir

        kept_dirs: list[str] = []
        for d in sorted(dirs):
            if d in cfg.exclude_dirs or d.startswith(".") and d != ".github":
                skip("excluded_dir")
                continue
            d_rel = f"{rel_dir}/{d}" if rel_dir else d
            if gi_patterns and _matches_gitignore(d_rel, d, gi_patterns):
                skip("gitignore")
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs

        if rel_dir and "/" not in rel_dir or (rel_dir and rel_dir.count("/") <= 2):
            if rel_dir:
                directories.add(rel_dir)

        for fname in sorted(files):
            discovered += 1
            rel_path = f"{rel_dir}/{fname}" if rel_dir else fname
            if include_prefixes and not any(rel_path.startswith(px) for px in include_prefixes):
                skip("path_filter")
                continue
            lower_name = fname.lower()
            if lower_name in LOCKFILE_NAMES or any(
                fnmatch.fnmatch(lower_name, g) for g in cfg.exclude_globs
            ):
                skip("excluded_pattern")
                continue
            if gi_patterns and _matches_gitignore(rel_path, fname, gi_patterns):
                skip("gitignore")
                continue

            fpath = Path(root) / fname
            ext = fpath.suffix.lower()
            classified = _classify_file(rel_path, fname, ext)
            if classified is None or classified[1] == "other":
                if fpath.suffix.lower() in BINARY_EXTENSIONS:
                    skip("binary")
                else:
                    skip("unsupported")
                continue

            lang, fkind, prio = classified
            if not cfg.include_tests and fkind == "code" and prio == 2:
                skip("excluded_tests")
                continue

            try:
                size = fpath.stat().st_size
            except OSError:
                skip("io_error")
                continue
            if size == 0:
                skip("empty")
                continue
            if size > cfg.max_file_bytes:
                skip("oversize")
                continue
            if _is_binary(fpath):
                skip("binary")
                continue

            if fkind == "manifest" and rel_dir:
                packages.add(rel_dir)
            elif lower_name == "__init__.py" and rel_dir:
                if rel_dir.count("/") <= 2:
                    packages.add(rel_dir)

            languages[lang] = languages.get(lang, 0) + 1
            candidates.append(
                FileEntry(
                    rel_path=rel_path,
                    abs_path=fpath,
                    language=lang,
                    file_kind=fkind,
                    size_bytes=size,
                    content_hash=_sha256_file(fpath),
                    priority=prio,
                )
            )

    # Sort deterministically: manifests/configs/readmes -> core code -> docs/tests
    candidates.sort(key=lambda e: (e.priority, len(e.rel_path), e.rel_path))
    capped = False
    if cfg.max_files > 0 and len(candidates) > cfg.max_files:
        capped = True
        overflow = len(candidates) - cfg.max_files
        skipped["max_files_limit"] = skipped.get("max_files_limit", 0) + overflow
        candidates = candidates[: cfg.max_files]

    # Check package.json workspaces if root manifest exists
    pkg_json = repo_dir / "package.json"
    if pkg_json.exists():
        try:
            pdata = json.loads(pkg_json.read_text(encoding="utf-8", errors="replace"))
            ws = pdata.get("workspaces")
            if isinstance(ws, dict):
                ws = ws.get("packages") or []
            if isinstance(ws, list):
                for item in ws[:12]:
                    packages.add(str(item).rstrip("/*"))
        except Exception:
            pass

    total_skipped = sum(skipped.values())
    return PreprocessResult(
        files_discovered=discovered,
        files_selected=candidates,
        files_skipped=total_skipped,
        skipped_reasons=skipped,
        languages=dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
        packages=sorted(packages)[:60],
        directories=sorted(directories)[:120],
        capped_by_limit=capped,
    )
