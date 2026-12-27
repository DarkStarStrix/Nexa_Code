"""Resolve reviewed Markdown ownership once, from the same Git commit as the text."""

from pathlib import PurePosixPath
import re
import tomllib

from nexa_code.repository import blob_matches

PROJECT = r"[a-z0-9][a-z0-9_-]{0,63}"
INACTIVE = {"archived", "retired", "superseded", "deprecated", "historical", "report"}


def ownership(rev, paths, registry, history):
    documents = [p for p in paths if p.endswith(".md")]
    if not isinstance(history, dict) or any(
        p not in documents or not isinstance(status, str) or status not in INACTIVE
        for p, status in history.items()
    ):
        raise ValueError("Invalid historical provenance")
    roots = []
    if registry is not None:
        if not isinstance(registry, str) or not registry.endswith(".toml"):
            raise ValueError("Invalid registry")
        entries = list(rev.entries(registry))
        if len(entries) != 1 or entries[0].path != registry or entries[0].size > 262144:
            raise ValueError("Missing or oversized registry")
        with rev.reader() as read:
            raw = read(entries[0])
        if not blob_matches(entries[0], raw):
            raise ValueError("Invalid registry blob")
        projects = tomllib.loads(raw.decode()).get("projects")
        if not isinstance(projects, dict) or not projects:
            raise ValueError("Missing projects")
        for name, info in projects.items():
            if not re.fullmatch(PROJECT, name) or not isinstance(info, dict):
                raise ValueError("Invalid project")
            state = info.get("lifecycle")
            if state not in ("active", "incubating", "retired", "archived"):
                raise ValueError("Unknown lifecycle")
            for field in ("documentation_root", "executable_root"):
                root = info.get(field, "")
                if root == "":
                    continue
                if (
                    not isinstance(root, str)
                    or root.startswith("/")
                    or str(PurePosixPath(root)) != root
                    or root == "."
                    or ".." in PurePosixPath(root).parts
                ):
                    raise ValueError("Invalid project root")
                roots.append((root + "/", name, state))
    result = {}
    for path in documents:
        owners = {
            (name, state) for prefix, name, state in roots if path.startswith(prefix)
        }
        if len(owners) > 1 or (
            not owners and path.startswith(("docs/projects/", "projects/"))
        ):
            raise ValueError("Ambiguous or missing project ownership")
        name, state = next(iter(owners), ("", ""))
        result[path] = (name, history.get(path, state if state in INACTIVE else ""))
    return result
