"""GitHub and local Git repository validation, metadata, cloning, and commit diffing."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

SECRET_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{12,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{12,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(Bearer|Basic)\s+[A-Za-z0-9._\-+/=]{8,}", re.I),
    re.compile(r"(https?://)([^/@\s]+):([^/@\s]+)@", re.I),
)


def redact_secrets(text: str | None) -> str:
    """Scrub tokens, API keys, and basic-auth credentials from strings."""

    if not text:
        return ""
    out = str(text)
    for idx, pat in enumerate(SECRET_PATTERNS):
        if idx == 4:
            out = pat.sub(r"\1[REDACTED]@", out)
        else:
            out = pat.sub("[REDACTED]", out)
    return out


def _git_base_cmd() -> list[str]:
    cmd = ["git"]
    if os.name == "nt":
        cmd.extend(["-c", "core.longpaths=true"])
        if os.environ.get("GIT_SSL_CAINFO"):
            cmd.extend(["-c", "http.sslBackend=openssl"])
    return cmd


def _git_env(token: str | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.pop("GITHUB_TOKEN", None)
    return env


def _run_git(
    args: list[str],
    *,
    cwd: Path | None = None,
    token: str | None = None,
    timeout: int = 240,
) -> subprocess.CompletedProcess[str]:
    cmd = _git_base_cmd()
    if token:
        raw = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
        cmd.extend(["-c", f"http.extraHeader=Authorization: Basic {raw}"])
    cmd.extend(args)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=_git_env(token),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


@dataclass
class RepoSourceSpec:
    source_kind: str  # "github" | "local"
    slug: str
    project_id: str
    url: str | None = None
    owner: str | None = None
    repo_name: str | None = None
    local_path: Path | None = None
    branch: str | None = None
    commit_sha: str | None = None


def parse_repo_source(
    source: str,
    branch: str | None = None,
    commit_sha: str | None = None,
) -> RepoSourceSpec:
    """Validate a GitHub URL or local filesystem repository path."""

    raw = (source or "").strip()
    if not raw:
        raise ValueError("Repository source URL or local path is required.")

    if re.match(r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$", raw) and not Path(raw).exists():
        raw = f"https://github.com/{raw}"

    if raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            raise ValueError("Only https://github.com/<owner>/<repo> URLs or local paths are supported.")
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) < 2:
            raise ValueError(f"Invalid GitHub repository URL: {redact_secrets(raw)}")
        owner = parts[0]
        repo_name = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
        inferred_branch = branch
        if len(parts) >= 4 and parts[2] == "tree" and not inferred_branch:
            inferred_branch = "/".join(parts[3:])
        slug = f"{owner}/{repo_name}"
        clean_url = f"https://github.com/{owner}/{repo_name}.git"
        pid = f"repo:{slug.lower()}"
        return RepoSourceSpec(
            source_kind="github",
            slug=slug,
            project_id=pid,
            url=clean_url,
            owner=owner,
            repo_name=repo_name,
            branch=inferred_branch,
            commit_sha=commit_sha.strip() if commit_sha else None,
        )

    if "://" in raw:
        raise ValueError("Unsupported URL scheme; use https://github.com/<owner>/<repo> or a local path.")

    local_path = Path(raw).expanduser().resolve()
    if not local_path.exists() or not local_path.is_dir():
        raise ValueError(f"Local repository directory does not exist: {local_path}")
    slug = local_path.name
    pid = f"repo:local/{slug.lower()}"
    return RepoSourceSpec(
        source_kind="local",
        slug=slug,
        project_id=pid,
        local_path=local_path,
        branch=branch,
        commit_sha=commit_sha.strip() if commit_sha else None,
    )


def fetch_github_metadata(
    owner: str,
    repo_name: str,
    token: str | None = None,
    timeout: int = 12,
    retries: int = 2,
) -> dict[str, Any]:
    """Retrieve repository metadata and branches via GitHub REST API with rate-limit handling."""

    tok = (token or os.environ.get("GITHUB_TOKEN") or "").strip() or None
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MemoryMesh-RepoIntel/2.0",
    }
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    def _get_json(url: str) -> tuple[Any, dict[str, str]]:
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                    return body, {k.lower(): v for k, v in resp.headers.items()}
            except urllib.error.HTTPError as exc:
                hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
                if exc.code == 403 and hdrs.get("x-ratelimit-remaining") == "0":
                    raise RuntimeError(
                        "GitHub API rate limit exhausted; continuing via Git protocol or provide GITHUB_TOKEN."
                    ) from exc
                if exc.code in {500, 502, 503, 504} and attempt < retries:
                    time.sleep(0.6 * (2**attempt))
                    continue
                if exc.code == 404:
                    raise RuntimeError(
                        f"GitHub repository '{owner}/{repo_name}' not found or private (set GITHUB_TOKEN if private)."
                    ) from exc
                raise RuntimeError(f"GitHub API error HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                if attempt < retries:
                    time.sleep(0.6 * (2**attempt))
                    continue
        raise RuntimeError(f"GitHub API unreachable: {redact_secrets(str(last_err))}")

    meta: dict[str, Any] = {
        "full_name": f"{owner}/{repo_name}",
        "default_branch": None,
        "branches": [],
        "description": None,
        "language": None,
        "stars": None,
        "private": False,
        "rate_limit_remaining": None,
        "api_source": "github_rest",
    }
    try:
        repo_json, hdrs = _get_json(f"https://api.github.com/repos/{owner}/{repo_name}")
        meta.update(
            {
                "default_branch": repo_json.get("default_branch"),
                "description": repo_json.get("description"),
                "language": repo_json.get("language"),
                "stars": repo_json.get("stargazers_count"),
                "private": bool(repo_json.get("private")),
                "rate_limit_remaining": hdrs.get("x-ratelimit-remaining"),
            }
        )
        branches_json, _ = _get_json(
            f"https://api.github.com/repos/{owner}/{repo_name}/branches?per_page=30"
        )
        if isinstance(branches_json, list):
            meta["branches"] = [b.get("name") for b in branches_json if b.get("name")]
        return meta
    except Exception as exc:
        # Fallback cleanly to git ls-remote so public repos still work under API rate-limits.
        proc = _run_git(
            ["ls-remote", "--heads", "--symref", f"https://github.com/{owner}/{repo_name}.git"],
            token=tok,
            timeout=25,
        )
        if proc.returncode == 0:
            branches: list[str] = []
            default_br = None
            for line in proc.stdout.splitlines():
                if line.startswith("ref: refs/heads/"):
                    default_br = line.split("refs/heads/", 1)[1].split()[0]
                elif "\trefs/heads/" in line:
                    branches.append(line.split("\trefs/heads/", 1)[1].strip())
            meta["default_branch"] = default_br or (branches[0] if branches else "main")
            meta["branches"] = branches[:30]
            meta["api_source"] = "git_ls_remote_fallback"
            meta["warning"] = redact_secrets(str(exc))
            return meta
        raise RuntimeError(redact_secrets(str(exc))) from exc


@dataclass
class RepoCheckout:
    spec: RepoSourceSpec
    repo_dir: Path
    commit_sha: str
    branch: str
    commit_author: str
    commit_date: str
    commit_message: str
    metadata: dict[str, Any] = field(default_factory=dict)
    is_temp: bool = False


def read_commit_info(repo_dir: Path, ref: str = "HEAD") -> dict[str, str]:
    git_dir = repo_dir / ".git"
    if not git_dir.exists():
        return {
            "sha": "working-tree",
            "branch": "local",
            "author": "local",
            "date": time.strftime("%Y-%m-%d", time.gmtime()),
            "message": "Local directory snapshot",
        }
    log_proc = _run_git(
        ["log", "-1", "--format=%H|%an|%cs|%s", ref],
        cwd=repo_dir,
        timeout=30,
    )
    sha, author, cdate, msg = "unknown", "unknown", time.strftime("%Y-%m-%d", time.gmtime()), ""
    if log_proc.returncode == 0 and "|" in log_proc.stdout:
        parts = log_proc.stdout.strip().split("|", 3)
        if len(parts) == 4:
            sha, author, cdate, msg = parts[0], parts[1], parts[2], parts[3]
    br_proc = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir, timeout=15)
    branch = br_proc.stdout.strip() if br_proc.returncode == 0 else "HEAD"
    return {"sha": sha, "branch": branch, "author": author, "date": cdate, "message": msg}


def list_commit_history(repo_dir: Path, limit: int = 20) -> list[dict[str, str]]:
    if not (repo_dir / ".git").exists():
        return [read_commit_info(repo_dir)]
    proc = _run_git(
        ["log", f"-n{int(limit)}", "--format=%H|%an|%cs|%s"],
        cwd=repo_dir,
        timeout=30,
    )
    items: list[dict[str, str]] = []
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                items.append(
                    {"sha": parts[0], "author": parts[1], "date": parts[2], "message": parts[3]}
                )
    return items


def diff_commits(repo_dir: Path, base_sha: str, head_sha: str) -> list[dict[str, str]]:
    """Return file-level A/M/D/R changes between two commits in a git checkout."""

    if not (repo_dir / ".git").exists():
        return []
    proc = _run_git(
        ["diff", "--name-status", "--no-renames", base_sha, head_sha],
        cwd=repo_dir,
        timeout=60,
    )
    changes: list[dict[str, str]] = []
    if proc.returncode != 0:
        return changes
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2:
            changes.append({"status": parts[0].strip(), "path": parts[1].strip()})
    return changes


def prepare_repository(
    source: str,
    dest_dir: Path | None = None,
    *,
    branch: str | None = None,
    commit_sha: str | None = None,
    token: str | None = None,
    depth: int = 2,
    progress_cb: Callable[[str, str, float], None] | None = None,
) -> RepoCheckout:
    """Clone/checkout a GitHub repository or inspect a local repository at a commit/branch."""

    def _emit(stage: str, msg: str, pct: float) -> None:
        if progress_cb:
            progress_cb(stage, msg, pct)

    spec = parse_repo_source(source, branch=branch, commit_sha=commit_sha)
    tok = (token or os.environ.get("GITHUB_TOKEN") or "").strip() or None

    if spec.source_kind == "local":
        assert spec.local_path is not None
        repo_dir = spec.local_path
        _emit("checkout", f"Inspecting local repository {repo_dir.name}", 0.08)
        if spec.commit_sha and (repo_dir / ".git").exists():
            proc = _run_git(["checkout", "--quiet", spec.commit_sha], cwd=repo_dir, timeout=60)
            if proc.returncode != 0:
                raise RuntimeError(f"Failed to checkout commit {spec.commit_sha}: {redact_secrets(proc.stderr)}")
        elif spec.branch and (repo_dir / ".git").exists():
            proc = _run_git(["checkout", "--quiet", spec.branch], cwd=repo_dir, timeout=60)
            if proc.returncode != 0:
                raise RuntimeError(f"Failed to checkout branch {spec.branch}: {redact_secrets(proc.stderr)}")
        info = read_commit_info(repo_dir)
        return RepoCheckout(
            spec=spec,
            repo_dir=repo_dir,
            commit_sha=info["sha"],
            branch=spec.branch or info["branch"],
            commit_author=info["author"],
            commit_date=info["date"],
            commit_message=info["message"],
            metadata={"branches": [], "api_source": "local_git"},
            is_temp=False,
        )

    assert spec.owner and spec.repo_name and spec.url
    _emit("metadata", f"Fetching GitHub metadata for {spec.slug}", 0.04)
    meta: dict[str, Any] = {"full_name": spec.slug}
    try:
        meta = fetch_github_metadata(spec.owner, spec.repo_name, token=tok)
    except Exception as exc:
        meta["warning"] = redact_secrets(str(exc))

    target_dir = dest_dir
    is_temp = False
    if target_dir is None:
        target_dir = Path(tempfile.mkdtemp(prefix=f"mm_repo_{spec.repo_name}_"))
        is_temp = True
    else:
        target_dir.parent.mkdir(parents=True, exist_ok=True)

    _emit("clone", f"Cloning {spec.slug} (depth={depth})", 0.12)
    base_args = ["clone", "--quiet", "--depth", str(max(1, depth)), "--no-tags"]
    if spec.branch:
        base_args.extend(["--branch", spec.branch, "--single-branch"])
    else:
        base_args.append("--single-branch")

    # Prefer partial clone filtering blobs >1 MB (which PreprocessConfig excludes anyway);
    # fall back cleanly if a remote/git build rejects --filter.
    filtered_args = base_args[:2] + ["--filter=blob:limit=1m"] + base_args[2:] + [spec.url, str(target_dir)]
    proc = _run_git(filtered_args, token=tok, timeout=300)
    if proc.returncode != 0:
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        proc = _run_git(base_args + [spec.url, str(target_dir)], token=tok, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Git clone failed for {spec.slug}: {redact_secrets(proc.stderr or proc.stdout)}"
            )

    if spec.commit_sha:
        _emit("checkout", f"Fetching commit {spec.commit_sha[:12]}", 0.18)
        co = _run_git(["checkout", "--quiet", spec.commit_sha], cwd=target_dir, timeout=60)
        if co.returncode != 0:
            fetch = _run_git(
                ["fetch", "--quiet", "--depth", "1", "origin", spec.commit_sha],
                cwd=target_dir,
                token=tok,
                timeout=180,
            )
            if fetch.returncode != 0:
                raise RuntimeError(
                    f"Unable to fetch commit {spec.commit_sha}: {redact_secrets(fetch.stderr)}"
                )
            co2 = _run_git(["checkout", "--quiet", "FETCH_HEAD"], cwd=target_dir, timeout=60)
            if co2.returncode != 0:
                raise RuntimeError(
                    f"Unable to checkout commit {spec.commit_sha}: {redact_secrets(co2.stderr)}"
                )

    info = read_commit_info(target_dir)
    chosen_branch = spec.branch or meta.get("default_branch") or info["branch"]
    return RepoCheckout(
        spec=spec,
        repo_dir=target_dir,
        commit_sha=info["sha"],
        branch=chosen_branch,
        commit_author=info["author"],
        commit_date=info["date"],
        commit_message=info["message"],
        metadata=meta,
        is_temp=is_temp,
    )
