"""Read only the explicitly requested parts of a sealed, completed trial."""

import json

from benchmarks.inputs import digest
from benchmarks.metrics import require
from benchmarks.qualification import _unique
from benchmarks.store import restore
from experimental.local_storage import check_path, local_only


class CompletedTrial:
    def __init__(self, root, seal):
        local_only()
        self.root = check_path(root)
        self._opened = {}
        self._files = {"decision-seal.json": seal}
        self._files = self.read("decision-seal.json")["sha256"]

    def _verify(self, name, expected):
        path = self.root / name
        require(
            path.is_relative_to(self.root) and check_path(path) == path,
            f"Redirected input: {name}",
        )
        require(digest(path) == expected, f"Digest mismatch: {name}")
        return path

    def read(self, name, *, expected=None):
        sealed = self._files[name]
        if expected is not None:
            require(expected == sealed, "Different receipt manifests")
        path = self._verify(name, sealed)
        self._opened[name] = sealed
        if path.suffix == ".gz":
            return restore(path)
        return json.loads(path.read_bytes(), object_pairs_hook=_unique)

    def recheck(self):
        # Never follow arbitrary manifest entries into sibling trials or keys.
        for name, sealed in self._opened.items():
            self._verify(name, sealed)
