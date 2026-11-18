from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .storage import KnowledgeStore


ACTIVE_GITHUB_REPOS = {
    "Nexa_Compute",
    "PyC",
    "autokernel",
    "CORAL",
}
KNOWLEDGE_GITHUB_REPOS = {
    "CSE-Repo-of-Advanced-Computation-ML-and-Systems-Engineering",
}


MANAGED_DIRS = [
    "Entities",
    "Sources",
    "00_Map",
    "00_Hub",
    "10_Code_and_Repos",
    "10_Code_Tech",
    "10_Code_Tech/GitHub_Repos",
    "10_Code_Tech/Local_Tech",
    "20_Tech_and_Systems",
    "20_Papers_and_Docs",
    "20_Papers_and_Docs/Papers",
    "20_Papers_and_Docs/Docs",
    "30_Docs_and_Papers",
    "30_Knowledge",
    "30_Knowledge/Repositories",
    "40_Knowledge",
    "40_Relationships",
    "50_Relationships",
]


def export_obsidian(store: KnowledgeStore, output_path: Path, *, topic: str | None = None) -> dict[str, Any]:
    output_path.mkdir(parents=True, exist_ok=True)
    _prepare_export(output_path)

    hub_dir = output_path / "00_Hub"
    code_dir = output_path / "10_Code_Tech"
    github_group_dir = code_dir / "GitHub_Repos"
    local_tech_group_dir = code_dir / "Local_Tech"
    docs_dir = output_path / "20_Papers_and_Docs"
    papers_group_dir = docs_dir / "Papers"
    docs_group_dir = docs_dir / "Docs"
    knowledge_dir = output_path / "30_Knowledge"
    knowledge_repo_dir = knowledge_dir / "Repositories"
    entity_dir = knowledge_dir / "Concepts"
    relationships_dir = output_path / "40_Relationships"
    for directory in (
        hub_dir,
        code_dir,
        github_group_dir,
        local_tech_group_dir,
        docs_dir,
        papers_group_dir,
        docs_group_dir,
        knowledge_dir,
        knowledge_repo_dir,
        relationships_dir,
        entity_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    graph = store.map_topic(topic or "", depth=2, limit=300) if topic else _full_graph(store)
    written: list[str] = []
    node_lookup = {int(node["id"]): node for node in graph["nodes"]}

    entity_links: list[str] = []
    for node in graph["nodes"]:
        filename = safe_filename(node["label"]) + ".md"
        entity_links.append(f"- [[30_Knowledge/Concepts/{filename[:-3]}|{node['label']}]]")
        body = entity_page(node, graph["edges"], node_lookup)
        path = entity_dir / filename
        path.write_text(body, encoding="utf-8")
        written.append(str(path))

    sources = store.list_sources(limit=500)
    code_projects: dict[str, list[str]] = {}
    doc_collections: dict[str, list[str]] = {}
    knowledge_repositories: dict[str, list[str]] = {}
    source_groups = {"code": [], "docs": [], "knowledge": []}
    for source in sources:
        if not should_export_source(source):
            continue
        layer = source_layer(source)
        group = source_project(source, layer)
        if layer == "code":
            parent_dir = github_group_dir if is_github_source(source) else local_tech_group_dir
            directory = source_project_dir(source, group, parent_dir)
            code_projects.setdefault(group, [])
        elif layer == "knowledge":
            directory = knowledge_repo_dir / safe_filename(group)
            knowledge_repositories.setdefault(group, [])
        else:
            parent_dir = papers_group_dir if is_paper_source(source) else docs_group_dir
            directory = parent_dir / safe_filename(group)
            doc_collections.setdefault(group, [])
        directory.mkdir(parents=True, exist_ok=True)
        filename = f"{source['id']}-{safe_filename(source['title'])}.md"
        relative_dir = directory.relative_to(output_path)
        link = f"- [[{relative_dir}/{filename[:-3]}|{source['title']}]]"
        source_groups[layer].append(link)
        if layer == "code":
            code_projects[group].append(link)
        elif layer == "knowledge":
            knowledge_repositories[group].append(link)
        else:
            doc_collections[group].append(link)
        path = directory / filename
        path.write_text(source_page(source, layer, group), encoding="utf-8")
        written.append(str(path))

    relationship_index = relationships_page(graph["edges"], node_lookup)
    relationship_path = relationships_dir / "README.md"
    relationship_path.write_text(relationship_index, encoding="utf-8")
    written.append(str(relationship_path))

    hub_pages = {
        hub_dir / "Lab Memory.md": hub_page(topic, source_groups, entity_links, code_projects, doc_collections),
        code_dir / "Code Tech.md": layer_page(
            "Code Tech",
            [
                f"- [[10_Code_Tech/Local_Tech/README|Local Tech]] ({sum(len(v) for k, v in code_projects.items() if not is_github_project(k, sources))})",
            ],
            ["[[00_Hub/Lab Memory|Lab Memory]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        github_group_dir / "Repos.md": layer_page(
            "Repos",
            project_links("10_Code_Tech/GitHub_Repos", github_projects(code_projects, sources)),
            ["[[10_Code_Tech/README|Code and Tech]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        local_tech_group_dir / "README.md": layer_page(
            "Local Tech",
            project_links("10_Code_Tech/Local_Tech", local_projects(code_projects, sources)),
            ["[[10_Code_Tech/README|Code and Tech]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        docs_dir / "README.md": layer_page(
            "Papers and Docs",
            [
                f"- [[20_Papers_and_Docs/Papers/README|Papers]] ({sum(len(v) for k, v in doc_collections.items() if 'paper' in k.lower())})",
                f"- [[20_Papers_and_Docs/Docs/README|Docs]] ({sum(len(v) for k, v in doc_collections.items() if 'paper' not in k.lower())})",
            ],
            ["[[00_Hub/Lab Memory|Lab Memory]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        papers_group_dir / "README.md": layer_page(
            "Papers",
            project_links("20_Papers_and_Docs/Papers", paper_collections(doc_collections)),
            ["[[20_Papers_and_Docs/README|Papers and Docs]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        docs_group_dir / "README.md": layer_page(
            "Docs",
            project_links("20_Papers_and_Docs/Docs", nonpaper_collections(doc_collections)),
            ["[[20_Papers_and_Docs/README|Papers and Docs]]", "[[30_Knowledge/README|Knowledge]]"],
        ),
        knowledge_dir / "Knowledge.md": layer_page(
            "Knowledge",
            knowledge_links(knowledge_repositories, entity_links, doc_collections),
            ["[[00_Hub/Lab Memory|Lab Memory]]", "[[40_Relationships/README|Relationships]]"],
        ),
        knowledge_repo_dir / "README.md": layer_page(
            "Knowledge Repositories",
            project_links("30_Knowledge/Repositories", knowledge_repositories),
            ["[[30_Knowledge/README|Knowledge]]"],
        ),
        entity_dir / "README.md": layer_page(
            "Concept Index",
            entity_links[:120],
            ["[[30_Knowledge/README|Knowledge]]", "[[40_Relationships/README|Relationships]]"],
        ),
    }
    for project, links in code_projects.items():
        parent_dir = github_group_dir if is_github_project(project, sources) else local_tech_group_dir
        project_dir = parent_dir / safe_filename(project)
        page_links = links
        if project == "Nexa Compute":
            msms_links = [link for link in links if "/MSMS Pipeline/" in link]
            non_msms_links = [link for link in links if "/MSMS Pipeline/" not in link]
            page_links = [
                f"- [[10_Code_Tech/Local_Tech/Nexa Compute/MSMS Pipeline/README|MSMS Pipeline]] ({len(msms_links)})",
                f"- [[10_Code_Tech/Local_Tech/Nexa Compute/General/README|General]] ({len(non_msms_links)})",
            ]
            hub_pages[local_tech_group_dir / "Nexa Compute" / "General" / "README.md"] = project_page(
                "Nexa Compute General",
                "10_Code_Tech/Local_Tech/Nexa Compute/README",
                "Nexa Compute",
                non_msms_links,
            )
        hub_pages[project_dir / "README.md"] = project_page(
            project,
            f"{parent_dir.relative_to(output_path)}/README",
            "GitHub Repos" if parent_dir == github_group_dir else "Local Tech",
            page_links,
        )
    msms_links = [link for link in code_projects.get("Nexa Compute", []) if "/MSMS Pipeline/" in link]
    if msms_links:
        hub_pages[local_tech_group_dir / "Nexa Compute" / "MSMS Pipeline" / "README.md"] = project_page(
            "MSMS Pipeline",
            "10_Code_Tech/Local_Tech/Nexa Compute/README",
            "Nexa Compute",
            msms_links,
        )
    for collection, links in doc_collections.items():
        parent_dir = papers_group_dir if "paper" in collection.lower() else docs_group_dir
        collection_dir = parent_dir / safe_filename(collection)
        hub_pages[collection_dir / "README.md"] = project_page(
            collection,
            f"{parent_dir.relative_to(output_path)}/README",
            "Papers" if parent_dir == papers_group_dir else "Docs",
            links,
        )
    for repository, links in knowledge_repositories.items():
        repository_dir = knowledge_repo_dir / safe_filename(repository)
        hub_pages[repository_dir / "README.md"] = project_page(
            repository,
            "30_Knowledge/Repositories/README",
            "Knowledge Repositories",
            links,
        )
    for path, body in hub_pages.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        written.append(str(path))

    _write_obsidian_settings(output_path)

    index_path = output_path / "Index.md"
    index_path.write_text(
        index_page(topic, source_groups, entity_links, code_projects, doc_collections, knowledge_repositories),
        encoding="utf-8",
    )
    written.append(str(index_path))
    return {
        "output_path": str(output_path),
        "files_written": len(written),
        "topic": topic,
        "layout": "radial-hub-v2",
        "layers": {
            "code_and_repos": len(source_groups["code"]),
            "papers_and_docs": len(source_groups["docs"]),
            "knowledge_repository_notes": len(source_groups["knowledge"]),
            "knowledge_entities": len(entity_links),
            "relationships": len(graph["edges"]),
            "code_projects": len(code_projects),
            "doc_collections": len(doc_collections),
            "knowledge_repositories": len(knowledge_repositories),
        },
    }


def clear_obsidian_export(output_path: Path) -> None:
    if output_path.exists():
        shutil.rmtree(output_path)


def entity_page(node: dict[str, Any], edges: list[dict[str, Any]], node_lookup: dict[int, dict[str, Any]]) -> str:
    lines = [
        f"# {node['label']}",
        "",
        f"Type: `{node['type']}`",
        "",
        "## Notes",
        "",
        "This concept is indexed for search. It is intentionally not linked into the visual graph.",
    ]
    return "\n".join(lines) + "\n"


def source_page(source: dict[str, Any], layer: str, group: str) -> str:
    layer_label = {
        "code": "Code and Tech",
        "docs": "Papers and Docs",
        "knowledge": "Knowledge",
    }[layer]
    return "\n".join(
        [
            f"# {source['title']}",
            "",
            "---",
            f"type: {source['source_type']}",
            f"layer: {layer}",
            f"source_id: {source['id']}",
            "---",
            "",
            f"Source id: `{source['id']}`",
            f"Type: `{source['source_type']}`",
            f"Domain: `{layer_label}`",
            f"Project: `{group}`",
            f"Path: `{source['path']}`",
            f"Chunks: `{source.get('chunk_count', 0)}`",
            "",
            "## Graph",
            "",
            "This source note is searchable but intentionally not linked into the visual graph.",
        ]
    ) + "\n"


def source_layer(source: dict[str, Any]) -> str:
    path = str(source.get("path", "")).lower()
    title = str(source.get("title", "")).lower()
    source_type = str(source.get("source_type", "")).lower()
    if is_knowledge_repo_source(source):
        return "knowledge"
    if "/staging/github/" in path:
        return "code"
    if any(token in path for token in ("/nexa_compute/", "/pyc/", "/auto_research/")):
        return "code"
    if source_type == "paper" or any(token in path for token in ("/sciml/", "/papers/", "/docs/")):
        return "docs"
    tech_tokens = (
        "nexa",
        "pyc",
        "gpu",
        "cuda",
        "docker",
        "kubernetes",
        "infra",
        "pipeline",
        "compiler",
        "training",
        "runtime",
        "nas",
    )
    if any(token in path or token in title for token in tech_tokens):
        return "code"
    return "docs"


def source_project(source: dict[str, Any], layer: str) -> str:
    path = str(source.get("path", "")).lower()
    raw_path = str(source.get("path", ""))
    title = str(source.get("title", "")).strip()
    source_type = str(source.get("source_type", "")).lower()
    if layer == "knowledge":
        return "CSE Knowledge Repository"
    if layer == "code":
        if "/staging/github/" in path:
            return f"{title} GitHub" if title else "GitHub"
        if "/nexa_compute/docs/projects/msms_pipeline/" in path:
            return "Nexa Compute"
        if "/nexa_compute/" in path:
            return "Nexa Compute"
        if "/pyc/" in path:
            return "PyC"
        if "/auto_research/" in path:
            return "Auto Research"
        return "Local Tech"
    if source_type == "paper":
        if "/msms_pipeline/" in path:
            return "MSMS Papers"
        if "/sciml/" in path:
            return "SciML Papers"
        return "Papers"
    if "/documents/docs/" in path:
        return "Documents"
    if "/nexa_compute/" in path:
        return "Nexa Documentation"
    return _parent_collection(raw_path)


def source_project_dir(source: dict[str, Any], group: str, parent_dir: Path) -> Path:
    path = str(source.get("path", "")).lower()
    if group == "Nexa Compute" and "/nexa_compute/docs/projects/msms_pipeline/" in path:
        return parent_dir / safe_filename(group) / "MSMS Pipeline"
    return parent_dir / safe_filename(group)


def should_export_source(source: dict[str, Any]) -> bool:
    path = str(source.get("path", "")).lower()
    title = str(source.get("title", "")).lower()
    name = Path(path).name
    if name.startswith("."):
        return False
    if "/.obsidian/" in path:
        return False
    if title in {".labmanifest", "app", "core-plugins", "graph"}:
        return False
    if is_github_source(source) and not is_active_github_source(source) and not is_knowledge_repo_source(source):
        return False
    return True


def is_github_source(source: dict[str, Any]) -> bool:
    return "/staging/github/" in str(source.get("path", "")).lower()


def is_active_github_source(source: dict[str, Any]) -> bool:
    title = str(source.get("title", "")).strip()
    return title in ACTIVE_GITHUB_REPOS


def is_knowledge_repo_source(source: dict[str, Any]) -> bool:
    title = str(source.get("title", "")).strip()
    return title in KNOWLEDGE_GITHUB_REPOS


def is_paper_source(source: dict[str, Any]) -> bool:
    path = str(source.get("path", "")).lower()
    source_type = str(source.get("source_type", "")).lower()
    return source_type == "paper" or "/sciml/" in path or "/papers/" in path


def is_github_project(project: str, sources: list[dict[str, Any]]) -> bool:
    for source in sources:
        if not should_export_source(source):
            continue
        if source_project(source, source_layer(source)) == project:
            return is_github_source(source)
    return False


def github_projects(projects: dict[str, list[str]], sources: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {name: links for name, links in projects.items() if is_github_project(name, sources)}


def local_projects(projects: dict[str, list[str]], sources: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {name: links for name, links in projects.items() if not is_github_project(name, sources)}


def paper_collections(collections: dict[str, list[str]]) -> dict[str, list[str]]:
    return {name: links for name, links in collections.items() if "paper" in name.lower()}


def nonpaper_collections(collections: dict[str, list[str]]) -> dict[str, list[str]]:
    return {name: links for name, links in collections.items() if "paper" not in name.lower()}


def knowledge_links(
    knowledge_repositories: dict[str, list[str]],
    entity_links: list[str],
    doc_collections: dict[str, list[str]],
) -> list[str]:
    links = [
        f"- [[20_Papers_and_Docs/README|Papers and Docs]] ({sum(len(v) for v in doc_collections.values())})",
        f"- [[30_Knowledge/Repositories/README|Knowledge Repositories]] ({sum(len(v) for v in knowledge_repositories.values())})",
    ]
    if entity_links:
        links.append(f"- [[30_Knowledge/Concepts/README|Concept Index]] ({len(entity_links)})")
    return links


def _parent_collection(path: str) -> str:
    parts = [part for part in Path(path).parts if part not in {"/", ""}]
    if len(parts) >= 2:
        return parts[-2].replace("_", " ").replace("-", " ").title()
    return "Documents"


def relationships_page(edges: list[dict[str, Any]], node_lookup: dict[int, dict[str, Any]]) -> str:
    lines = [
        "# Relationships",
        "",
        "## Relationships",
        "",
        "Indexed relationships remain queryable through the MCP server. This page is a leaf in the visual graph.",
    ]
    for edge in edges:
        source = node_lookup.get(int(edge["source"]), {"label": str(edge["source"])})
        target = node_lookup.get(int(edge["target"]), {"label": str(edge["target"])})
        lines.append(f"- {source['label']} -- {edge['relation']} -> {target['label']}")
        if edge.get("source_path"):
            lines.append(f"  Source: `{edge['source_path']}`")
    return "\n".join(lines) + "\n"


def layer_page(title: str, links: list[str], anchors: list[str]) -> str:
    lines = [
        f"# {title}",
        "",
        "## Indexed Contents",
        "",
    ]
    lines.extend(plain_link_summary(links))
    return "\n".join(lines) + "\n"


def project_page(project: str, parent_link: str, parent_title: str, links: list[str]) -> str:
    hub_links = [link for link in links if "/README|" in link]
    lines = [
        f"# {project}",
        "",
        f"Domain: `{parent_title}`",
        "",
        "## Indexed Contents",
        "",
    ]
    if links:
        lines.append(f"- Source notes indexed: `{len(links)}`")
        lines.append("- Detailed source notes are searchable but not linked into the visual graph.")
    else:
        lines.append("- No source notes exported for this project yet.")
    return "\n".join(lines) + "\n"


def project_links(root: str, groups: dict[str, list[str]]) -> list[str]:
    return [f"- [[{root}/{safe_filename(name)}/README|{name}]] ({len(links)})" for name, links in sorted(groups.items())]


def plain_link_summary(links: list[str]) -> list[str]:
    if not links:
        return ["- No notes exported for this layer yet."]
    summary: list[str] = []
    for link in links:
        match = re.search(r"\|([^\]]+)\]\]\s*(.*)$", link)
        if match:
            label = match.group(1)
            suffix = match.group(2).strip()
            summary.append(f"- {label} {suffix}".rstrip())
        else:
            summary.append(re.sub(r"\[\[([^|\]]+\|)?([^\]]+)\]\]", r"\2", link))
    return summary


def hub_page(
    topic: str | None,
    source_groups: dict[str, list[str]],
    entity_links: list[str],
    code_projects: dict[str, list[str]],
    doc_collections: dict[str, list[str]],
) -> str:
    knowledge_label = f"Knowledge ({len(source_groups['knowledge'])} knowledge notes)"
    if entity_links:
        knowledge_label = f"Knowledge ({len(entity_links)} concepts, {len(source_groups['knowledge'])} knowledge notes)"
    return "\n".join(
        [
            "# Lab Memory",
            "",
            f"Topic: `{topic or 'all indexed knowledge'}`",
            "",
            "## Primary Hubs",
            "",
            f"- [[10_Code_Tech/Code Tech]] ({sum(len(v) for k, v in code_projects.items() if not k.endswith(' GitHub'))})",
            f"- [[10_Code_Tech/GitHub_Repos/Repos]] ({sum(len(v) for k, v in code_projects.items() if k.endswith(' GitHub'))})",
            f"- [[30_Knowledge/Knowledge|{knowledge_label}]]",
            "",
            "## Project Hubs",
            "",
            f"- Code projects: `{len(code_projects)}`",
            f"- Doc collections: `{len(doc_collections)}`",
            "",
            "## Flow",
            "",
            "Visible graph nodes: Lab Memory, Code Tech, Repos, Knowledge.",
        ]
    ) + "\n"


def index_page(
    topic: str | None,
    source_groups: dict[str, list[str]],
    entity_links: list[str],
    code_projects: dict[str, list[str]],
    doc_collections: dict[str, list[str]],
    knowledge_repositories: dict[str, list[str]],
) -> str:
    lines = [
        "# Lab Memory",
        "",
        f"Topic: `{topic or 'all indexed knowledge'}`",
        "",
        "## Start Here",
        "",
        "Open `00_Hub/Lab Memory.md` for the graph root.",
        "",
        "## Counts",
        "",
        f"- Code and Tech Notes: `{len(source_groups['code'])}`",
        f"- Code Project Hubs: `{len(code_projects)}`",
        f"- Papers and Docs: `{len(source_groups['docs'])}`",
        f"- Doc Collection Hubs: `{len(doc_collections)}`",
        f"- Knowledge Repository Notes: `{len(source_groups['knowledge'])}`",
        f"- Knowledge Repository Hubs: `{len(knowledge_repositories)}`",
        f"- Knowledge Entities: `{len(entity_links)}`",
    ]
    return "\n".join(lines) + "\n"


def safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._ -]+", "", value).strip()
    value = re.sub(r"\s+", " ", value)
    return value[:120] or "untitled"


def is_exported_entity_label(label: str) -> bool:
    normalized = label.strip()
    if not normalized:
        return False
    if normalized.startswith(("!", "[", "]", "(", ")", "{", "}", "#")):
        return False
    if normalized.lower().startswith(("http", "www.", "badge", "build status", "license:")):
        return False
    if any(token in normalized.lower() for token in ("github stars", "github forks", "docker pulls", "conda-forge")):
        return False
    if len(normalized) < 3:
        return False
    alnum_count = sum(char.isalnum() for char in normalized)
    return alnum_count >= 3


def _prepare_export(output_path: Path) -> None:
    for name in MANAGED_DIRS:
        path = output_path / name
        if path.exists():
            shutil.rmtree(path)


def _write_obsidian_settings(output_path: Path) -> None:
    obsidian_dir = output_path / ".obsidian"
    obsidian_dir.mkdir(exist_ok=True)
    settings = {
        "app.json": '{\n  "alwaysUpdateLinks": true,\n  "attachmentFolderPath": "Attachments",\n  "newFileLocation": "current"\n}\n',
        "core-plugins.json": '[\n  "file-explorer",\n  "global-search",\n  "switcher",\n  "graph",\n  "backlink",\n  "outgoing-link",\n  "tag-pane",\n  "page-preview"\n]\n',
        "graph.json": '{\n  "collapse-filter": false,\n  "search": "",\n  "showTags": true,\n  "showAttachments": false,\n  "hideUnresolved": false,\n  "showOrphans": false,\n  "collapse-color-groups": true,\n  "colorGroups": [],\n  "collapse-display": false,\n  "showArrow": false,\n  "textFadeMultiplier": 0,\n  "nodeSizeMultiplier": 1.25,\n  "lineSizeMultiplier": 1,\n  "collapse-forces": false,\n  "centerStrength": 0.75,\n  "repelStrength": 8,\n  "linkStrength": 1,\n  "linkDistance": 280,\n  "scale": 1,\n  "close": false\n}\n',
    }
    for filename, body in settings.items():
        path = obsidian_dir / filename
        path.write_text(body, encoding="utf-8")


def _full_graph(store: KnowledgeStore) -> dict[str, Any]:
    return {
        "topic": "all",
        "nodes": [],
        "edges": [],
    }
