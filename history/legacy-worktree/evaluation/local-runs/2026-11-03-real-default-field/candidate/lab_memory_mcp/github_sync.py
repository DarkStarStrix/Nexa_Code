from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .config import LabMemoryConfig
from .ingest import IngestResult, reindex
from .storage import KnowledgeStore


Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class GitHubSyncResult:
    owner: str
    staged_path: Path
    repo_count: int
    files_written: int
    indexed: IngestResult


def sync_github(
    config: LabMemoryConfig,
    store: KnowledgeStore,
    *,
    owner: str,
    limit: int = 100,
    runner: Runner | None = None,
) -> GitHubSyncResult:
    run = runner or _run
    repos = _list_repos(owner, limit, run)
    staged_root = config.data_dir / "staging" / "github" / owner
    staged_root.mkdir(parents=True, exist_ok=True)

    files_written = 0
    for repo in repos:
        name_with_owner = str(repo["nameWithOwner"])
        repo_name = name_with_owner.split("/", 1)[-1]
        readme = _readme_text(name_with_owner, run)
        note = _repo_note(repo, readme)
        path = staged_root / f"{_safe_filename(repo_name)}.md"
        path.write_text(note, encoding="utf-8")
        files_written += 1

    manifest = {
        "schema": "lab-memory-github-sync-v1",
        "owner": owner,
        "generated_at": time.time(),
        "repo_count": len(repos),
        "files_written": files_written,
    }
    (staged_root / ".labmanifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    scoped_config = config.__class__(**{**config.__dict__, "roots": [*config.roots, staged_root]})
    indexed = reindex(scoped_config, store, scope=str(staged_root))
    return GitHubSyncResult(
        owner=owner,
        staged_path=staged_root,
        repo_count=len(repos),
        files_written=files_written,
        indexed=indexed,
    )


def _list_repos(owner: str, limit: int, run: Runner) -> list[dict[str, Any]]:
    result = run(
        [
            "gh",
            "repo",
            "list",
            owner,
            "--limit",
            str(limit),
            "--json",
            "nameWithOwner,description,isPrivate,primaryLanguage,updatedAt,url,repositoryTopics",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh repo list failed: {result.stderr.strip() or result.stdout.strip()}")
    return list(json.loads(result.stdout or "[]"))


def _readme_text(name_with_owner: str, run: Runner) -> str:
    result = run(["gh", "api", f"repos/{name_with_owner}/readme", "-H", "Accept: application/vnd.github.raw"])
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def _repo_note(repo: dict[str, Any], readme: str) -> str:
    name_with_owner = str(repo["nameWithOwner"])
    repo_name = name_with_owner.split("/", 1)[-1]
    language = _language_name(repo.get("primaryLanguage"))
    topics = _topic_names(repo.get("repositoryTopics"))
    visibility = "private" if repo.get("isPrivate") else "public"
    topic_links = " ".join(f"[[{topic}]]" for topic in topics) if topics else "[[untagged]]"
    language_link = f"[[{language}]]" if language else "[[unknown language]]"
    description = str(repo.get("description") or "").strip()

    lines = [
        "---",
        "type: github_repository",
        f"name: {repo_name}",
        f"owner: {name_with_owner.split('/', 1)[0]}",
        f"name_with_owner: {name_with_owner}",
        f"visibility: {visibility}",
        f"url: {repo.get('url', '')}",
        f"updated_at: {repo.get('updatedAt', '')}",
        f"language: {language}",
        f"topics: {', '.join(topics)}",
        "---",
        "",
        f"# {repo_name}",
        "",
        f"Source: [[GitHub]]",
        f"Owner: [[{name_with_owner.split('/', 1)[0]}]]",
        f"Language: {language_link}",
        f"Topics: {topic_links}",
        f"Visibility: [[{visibility} repository]]",
        "",
    ]
    if description:
        lines.extend(["## Description", "", description, ""])
    if readme:
        lines.extend(["## README", "", readme, ""])
    return "\n".join(lines)


def _language_name(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or "").strip()
    return ""


def _topic_names(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        if isinstance(item, dict) and item.get("name"):
            names.append(str(item["name"]))
    return names


def _safe_filename(value: str) -> str:
    keep = [ch if ch.isalnum() or ch in {"-", "_", "."} else "-" for ch in value]
    return "".join(keep).strip(".-")[:120] or "repo"


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False)
