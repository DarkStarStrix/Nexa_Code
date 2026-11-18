from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lab_memory_mcp.config import LabMemoryConfig, RegistryNode, RegistrySource
from lab_memory_mcp.github_sync import sync_github
from lab_memory_mcp.ingest import reindex
from lab_memory_mcp.lifecycle import lifecycle_status
from lab_memory_mcp.management import management_status, nas_status, storage_status
from lab_memory_mcp.mcp_server import McpServer
from lab_memory_mcp.obsidian import export_obsidian
from lab_memory_mcp.registry import list_registered_sources, node_health, source_health, write_source_manifest
from lab_memory_mcp.storage import KnowledgeStore
from lab_memory_mcp.v3 import build_v3_spec


class LabMemoryTests(unittest.TestCase):
    def test_ingest_search_note_graph_export_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "docs"
            root.mkdir()
            (root / "gpu-training.md").write_text(
                "# GPU Training Handbook\n\nRemote GPU training uses Docker, CUDA, and benchmark reports.\n\n"
                "See [[Operator Learning]] and #infra.\n",
                encoding="utf-8",
            )
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(roots=[root], db_path=db_path, obsidian_export_path=Path(temp) / "vault")
            store = KnowledgeStore(db_path)

            result = reindex(config, store)
            self.assertEqual(result.errors, 0)
            self.assertEqual(result.indexed, 1)

            results = store.search("remote GPU", limit=5)
            self.assertEqual(len(results), 1)
            self.assertIn("Docker", results[0].text)
            self.assertIsInstance(store.search("C++/CUDA:path?", limit=5), list)

            note_id = store.append_note(
                title="GPU training decision",
                body="Use private runners for sensitive training notes.",
                tags=["infra"],
                links=["GPU Training Handbook"],
            )
            self.assertGreater(note_id, 0)

            graph = store.map_topic("GPU", depth=2)
            self.assertTrue(graph["nodes"])
            exported = export_obsidian(store, config.obsidian_export_path, topic="GPU")
            self.assertGreater(exported["files_written"], 0)
            self.assertTrue((config.obsidian_export_path / "Index.md").exists())

            server = McpServer(config)
            response = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test"}},
                }
            )
            self.assertEqual(response["result"]["serverInfo"]["name"], "lab-memory")
            tools = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            self.assertIn("search_knowledge", {t["name"] for t in tools["result"]["tools"]})
            self.assertIn("recent_activity", {t["name"] for t in tools["result"]["tools"]})
            call = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "search_knowledge", "arguments": {"query": "sensitive CUDA"}},
                }
            )
            payload = call["result"]["structuredContent"]
            self.assertEqual(payload["results"][0]["title"], "GPU Training Handbook")
            self.assertEqual(payload["notes"][0]["title"], "GPU training decision")
            activity = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "recent_activity", "arguments": {"limit": 5}},
                }
            )["result"]["structuredContent"]
            self.assertIn("note_appended", {event["event_type"] for event in activity["events"]})
            self.assertIn("source_indexed", {event["event_type"] for event in activity["events"]})
            json.dumps(call)

    def test_reindex_scope_must_be_allowlisted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "allowed"
            other = Path(temp) / "other"
            root.mkdir()
            other.mkdir()
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(roots=[root], db_path=db_path)
            store = KnowledgeStore(db_path)
            with self.assertRaises(ValueError):
                reindex(config, store, scope=str(other))

    def test_repeated_entities_do_not_break_edges(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "docs"
            root.mkdir()
            (root / "a.md").write_text("# Shared\n\nSee [[Repeated Entity]].\n", encoding="utf-8")
            (root / "b.md").write_text("# Other\n\nSee [[Repeated Entity]].\n", encoding="utf-8")
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(roots=[root], db_path=db_path)
            store = KnowledgeStore(db_path)
            result = reindex(config, store)
            self.assertEqual(result.errors, 0)
            self.assertEqual(result.indexed, 2)

    def test_v2_source_registry_health_manifest_and_mcp_tools(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            source_root = Path(temp) / "nas" / "LabMemory" / "raw" / "papers"
            source_root.mkdir(parents=True)
            (source_root / "paper.md").write_text("# Local Paper\n\nNAS source with operator learning notes.\n", encoding="utf-8")
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(
                roots=[source_root],
                sources=[
                    RegistrySource(
                        name="nas_papers",
                        path=source_root,
                        kind="papers",
                        tags=["nas", "papers"],
                    )
                ],
                nodes=[
                    RegistryNode(
                        name="nas",
                        kind="storage",
                        address="local_mount",
                        roles=["archive"],
                        mount=source_root.parent.parent,
                    )
                ],
                db_path=db_path,
            )
            store = KnowledgeStore(db_path)
            self.assertEqual(source_health(config, store, "nas_papers")["indexable_count"], 1)
            result = reindex(config, store, scope=str(source_root))
            self.assertEqual(result.errors, 0)
            health = source_health(config, store, "nas_papers")
            self.assertEqual(health["indexed_sources"], 1)
            self.assertTrue(node_health(config, "nas")["mount_exists"])
            self.assertEqual(len(list_registered_sources(config, store)), 1)
            manifest = write_source_manifest(config, store, "nas_papers")
            self.assertTrue(Path(manifest["manifest_path"]).exists())

            server = McpServer(config)
            tools = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            tool_names = {t["name"] for t in tools["result"]["tools"]}
            self.assertIn("source_health", tool_names)
            self.assertIn("management_status", tool_names)
            self.assertIn("storage_status", tool_names)
            self.assertIn("nas_status", tool_names)
            self.assertIn("lifecycle_status", tool_names)
            self.assertIn("v3_spec", tool_names)
            call = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "source_health", "arguments": {"name": "nas_papers"}},
                }
            )
            self.assertEqual(call["result"]["structuredContent"]["indexed_sources"], 1)
            self.assertEqual(server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "v3_spec", "arguments": {}}})["result"]["structuredContent"]["version"], "v3-foundation")

    def test_v3_foundation_surfaces_report_expected_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "docs"
            root.mkdir()
            (root / "paper.md").write_text("# Protein Note\n\nDiffusion models link to [[Protein Folding]].\n", encoding="utf-8")
            nas_mount = Path(temp) / "Volumes" / "LabNAS"
            nas_mount.mkdir(parents=True)
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(
                roots=[root],
                sources=[
                    RegistrySource(name="papers", path=root, kind="papers", tags=["papers", "sciml"]),
                    RegistrySource(name="critical_repo", path=root, kind="repository_docs", tags=["critical", "repo", "docs"]),
                ],
                nodes=[RegistryNode(name="nas", kind="storage", address="local_mount", roles=["archive"], mount=nas_mount)],
                db_path=db_path,
                obsidian_export_path=Path(temp) / "vault",
            )
            store = KnowledgeStore(db_path)
            reindex(config, store)

            spec = build_v3_spec(config)
            self.assertEqual(spec["version"], "v3-foundation")
            self.assertEqual(spec["storage_model"]["mode"], "hybrid")

            storage = storage_status(config, store)
            self.assertTrue(storage["local_store"]["db_exists"])

            nas = nas_status(config)
            self.assertTrue(nas["mounted"])
            self.assertEqual(nas["name"], "nas")

            lifecycle = lifecycle_status(config, store)
            self.assertIn("critical_repo", lifecycle["protected_sources"])
            self.assertIn("papers", lifecycle["retained_sources"])

            status = management_status(config, store)
            self.assertEqual(status["spec_version"], "v3-foundation")
            self.assertTrue(status["local_only"])

    def test_github_sync_stages_and_indexes_repo_notes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "index.sqlite"
            config = LabMemoryConfig(roots=[], db_path=db_path)
            store = KnowledgeStore(db_path)

            def fake_runner(args: list[str]):
                class Result:
                    def __init__(self, stdout: str, returncode: int = 0):
                        self.stdout = stdout
                        self.returncode = returncode

                if args[:3] == ["gh", "repo", "list"]:
                    return Result(
                        json.dumps(
                            [
                                {
                                    "nameWithOwner": "DarkStarStrix/TestRepo",
                                    "description": "GPU infrastructure notes",
                                    "isPrivate": True,
                                    "primaryLanguage": {"name": "Python"},
                                    "repositoryTopics": [{"name": "gpu"}, {"name": "infrastructure"}],
                                    "updatedAt": "2026-04-23T00:00:00Z",
                                    "url": "https://github.com/DarkStarStrix/TestRepo",
                                }
                            ]
                        )
                    )
                if args[:2] == ["gh", "api"]:
                    return Result("# TestRepo\n\nUses [[CUDA]] and scheduling notes.")
                return Result("", 1)

            result = sync_github(config, store, owner="DarkStarStrix", limit=1, runner=fake_runner)
            self.assertEqual(result.repo_count, 1)
            self.assertEqual(result.indexed.errors, 0)
            self.assertEqual(result.indexed.indexed, 2)
            self.assertTrue((result.staged_path / "TestRepo.md").exists())
            self.assertTrue(store.search("CUDA infrastructure", limit=5))


if __name__ == "__main__":
    unittest.main()
