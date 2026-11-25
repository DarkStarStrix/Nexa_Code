"""Access immutable Git objects under the Nexa_Code registry and exclusion policy."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess

from .config import CodeConfig, find_source


@dataclass(frozen=True)
class Entry:
    path: str
    oid: str
    size: int


def blob_matches(entry: Entry, data: bytes) -> bool:
    digest = hashlib.new("sha1" if len(entry.oid) == 40 else "sha256")
    digest.update(f"blob {len(data)}\0".encode())
    digest.update(data)
    return digest.hexdigest() == entry.oid


def valid_scope(scope: str) -> str:
    if not isinstance(scope, str) or (
        scope and any(part in {"", ".", ".."} for part in scope.split("/"))
    ):
        raise ValueError("scope must be a repository-relative directory")
    return scope


def git_command() -> str:
    executable = os.environ.get("NEXA_CODE_GIT_EXECUTABLE")
    if not executable:
        return "git"
    path = Path(executable)
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("NEXA_CODE_GIT_EXECUTABLE must identify an absolute executable file.")
    return executable


class Revision:
    def __init__(self, config: CodeConfig, repo: str, sha: str):
        self._initialize(config, repo, sha, head=False)

    @classmethod
    def at_head(cls, config: CodeConfig, repo: str):
        revision = cls.__new__(cls)
        revision._initialize(config, repo, None, head=True)
        return revision

    def _initialize(self, config, repo, sha, *, head):
        source = find_source(config, repo)
        if source.kind != "repository":
            raise ValueError("Code search requires a source of kind repository.")
        if not head and (not isinstance(sha, str) or not re.fullmatch(
            r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})", sha
        )):
            raise ValueError("Provide the full hexadecimal commit SHA.")
        self.config = config
        self.repo = repo
        self.root = source.path.resolve(strict=True)
        self.executable = git_command()
        requested = "HEAD" if head else sha.lower()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1"
        )
        try:
            identity = self.git("rev-parse", "--show-toplevel", "--verify", requested + "^{commit}")
        except subprocess.CalledProcessError as exc:
            raise ValueError("Commit unavailable in this repository.") from exc
        # Split from the right: the repository path itself may contain a newline.
        raw_root, raw_sha = identity.removesuffix(b"\n").rsplit(b"\n", 1)
        if Path(os.fsdecode(raw_root)).resolve() != self.root:
            raise ValueError("The registered path must be the repository working-tree root.")
        resolved = raw_sha.decode()
        if not head and resolved != requested:
            raise ValueError("The supplied SHA must identify the commit itself.")
        self.sha = resolved

    def git(self, *args: str) -> bytes:
        return subprocess.check_output(
            [self.executable, *args], cwd=self.root, env=self.env, stderr=subprocess.PIPE
        )

    def tree_entries(self, sha, *paths, exact=False):
        """Yield each tracked path and its eligible entry, if any."""
        selected = set(paths) if exact else None
        filters = ["--", *paths] if paths else []
        tree = self.git("--literal-pathspecs", "ls-tree", "-rlz", sha, *filters)
        for record in tree.split(b"\0"):
            if not record:
                continue
            metadata, raw_path = record.split(b"\t", 1)
            name = os.fsdecode(raw_path)
            if selected is not None and name not in selected:
                continue
            mode, _, oid, size = metadata.split()
            path = Path(name)
            if (
                mode not in {b"100644", b"100755"}
                or int(size) > self.config.max_file_bytes
                or self.config.ignore_dirs.intersection(path.parts[:-1])
                or path.name in self.config.ignore_names
                or path.name.startswith(".env.")
                or path.suffix.lower() in self.config.ignore_exts
            ):
                yield name, None
            else:
                yield name, Entry(name, oid.decode(), int(size))

    def entries(self, path_filter: str | None = None, *additional_paths: str) -> Iterator[Entry]:
        self.excluded = 0
        paths = (path_filter, *additional_paths) if path_filter is not None else ()
        for _, entry in self.tree_entries(self.sha, *paths):
            if entry is None:
                self.excluded += 1
            else:
                yield entry

    def first_parent(self):
        parents = self.git("rev-list", "--parents", "--max-count=1", self.sha).decode().split()
        return parents[1] if len(parents) > 1 else None

    def changed_paths(self, base):
        # Rename detection is unnecessary for membership. An addition reuses
        # extraction by blob ID, while the old path is removed from this SHA.
        names = self.git("diff-tree", "--no-commit-id", "--no-renames", "--no-relative",
                         "--ignore-submodules=none", "-r", "-z", "--name-only",
                         base + "^{tree}", self.sha + "^{tree}", "--")
        return tuple(dict.fromkeys(os.fsdecode(name) for name in names.split(b"\0") if name))

    @contextmanager
    def reader(self):
        with subprocess.Popen(
            [self.executable, "cat-file", "--batch"],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc:

            def read(entry: Entry) -> bytes:
                proc.stdin.write(entry.oid.encode() + b"\n")
                proc.stdin.flush()
                if proc.stdout.readline().split() != [
                    entry.oid.encode(),
                    b"blob",
                    str(entry.size).encode(),
                ]:
                    raise OSError("Missing or unexpected Git blob")
                data = proc.stdout.read(entry.size)
                if len(data) != entry.size or proc.stdout.read(1) != b"\n":
                    raise OSError("Incomplete Git blob")
                return data

            try:
                yield read
            finally:
                proc.stdin.close()


def search_code(config, repo, sha, query, limit=50):
    revision = Revision(config, repo, sha)
    if (
        not isinstance(query, str)
        or not query
        or len(query) > 4096
        or any(c in query for c in "\n\r\0")
    ):
        raise ValueError(
            "Provide a nonempty single-line literal of at most 4096 characters."
        )
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer from 1 to 200.")
    needle = query.encode()
    matches = []
    result = {"repo": repo, "sha": revision.sha, "matches": matches, "truncated": False}
    with revision.reader() as read:
        for entry in revision.entries():
            data = read(entry)
            if b"\0" in data or needle not in data:
                continue
            for line, body in enumerate(BytesIO(data), 1):
                if needle in body:
                    if len(matches) == limit:
                        result["truncated"] = True
                        return result
                    matches.append({"path": entry.path, "line": line})
    return result


def read_code(config, repo, sha, path, start_line=1, end_line=None, scope=""):
    revision = Revision(config, repo, sha)
    valid_scope(scope)
    if (
        not isinstance(path, str)
        or not path
        or any(p in {"", ".", ".."} for p in path.split("/"))
    ):
        raise ValueError("Provide a repository-relative file path")
    if scope and not path.startswith(scope + "/"):
        raise ValueError("Path is outside the selected scope")
    if type(start_line) is not int or start_line < 1:
        raise ValueError("start_line must be a positive integer")
    if end_line is None:
        end_line = start_line + 39
    if type(end_line) is not int or not start_line <= end_line < start_line + 200:
        raise ValueError("Request between 1 and 200 lines")
    entry = next((item for item in revision.entries(path) if item.path == path), None)
    if entry is None:
        raise ValueError("No eligible file at this revision and path")
    data = revision.git("cat-file", "blob", entry.oid)
    if b"\0" in data:
        raise ValueError("Binary file")
    lines = []
    for number, body in enumerate(BytesIO(data), 1):
        if number > end_line:
            break
        if number >= start_line:
            lines.append(body)
    if not lines:
        raise ValueError("Start line is outside the file")
    if sum(map(len, lines)) > 65536:
        raise ValueError("Excerpt exceeds 64 KiB; request fewer lines")
    excerpt = b"".join(lines)
    encoding = "utf-8"
    try:
        text = excerpt.decode(encoding)
    except UnicodeDecodeError:
        # ISO-8859-1 is reversible for arbitrary non-UTF8 bytes.
        encoding = "iso-8859-1"
        text = excerpt.decode(encoding)
    return {
        "repo": repo,
        "sha": revision.sha,
        "blob": entry.oid,
        "path": path,
        "start_line": start_line,
        "end_line": start_line + len(lines) - 1,
        "encoding": encoding,
        "text": text,
    }
