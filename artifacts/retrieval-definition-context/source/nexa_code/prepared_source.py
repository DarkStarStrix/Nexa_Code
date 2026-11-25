"""Batch-verify source bytes and reuse bounded read-only parse results."""

from collections import OrderedDict
from threading import Lock

from .evidence import verified_blob
from .navigation import File, Query
from .pairing import ParsedSources
from .retrieval import requested_file


# Keep the input-byte ceiling, with room for more small files when their
# combined verified keys fit. A hit still requires identity and exact bytes.
parsed_file = ParsedSources(byte_limit=8 * 1024 * 1024, entry_limit=512, factory=File)


# Retain more verified parses when their combined keys fit. Eight 512 KiB
# files set the previous input-byte ceiling. Keep small files independent.
parsed_large_file = ParsedSources(byte_limit=4 * 1024 * 1024, entry_limit=64, factory=File)


_SOURCE_MEMBERSHIP_LIMIT = 2048
_source_membership = OrderedDict()
_source_membership_lock = Lock()


class VerifiedSourceBytes:
    """Bounded bytes from successful verification of an immutable Git snapshot."""

    def __init__(self, byte_limit, entry_limit):
        self.byte_limit = byte_limit
        self.entry_limit = entry_limit
        self.bytes_used = 0
        self.entries = OrderedDict()
        self.lock = Lock()

    def read(self, snapshot, entry, original):
        key = (snapshot, entry.oid, entry.size)
        with self.lock:
            data = self.entries.get(key)
            if data is not None:
                self.entries.move_to_end(key)
        if data is not None:
            return verified_blob(lambda _: data, entry)
        data = verified_blob(original, entry)
        if len(data) > 512 * 1024:
            return data
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return data
            self.entries[key] = data
            self.bytes_used += len(data)
            while self.bytes_used > self.byte_limit or len(self.entries) > self.entry_limit:
                _, evicted = self.entries.popitem(last=False)
                self.bytes_used -= len(evicted)
        return data


_verified_source_bytes = VerifiedSourceBytes(8 * 1024 * 1024, 512)


class PreparedQuery(Query):
    def __init__(self, *args, batch_lifetime=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._batch_lifetime = batch_lifetime

    def _load(self, path):
        file = requested_file(self.rev)
        if file is not None and path != file:
            return None
        return super()._load(path)

    def _file(self, entry, data):
        if len(data) <= 64 * 1024:
            return parsed_file(entry, data)
        if len(data) <= 512 * 1024:
            return parsed_large_file(entry, data)
        return File(entry, data)

    def _read_verified_entry(self, entry):
        if self._batch_read is None:
            return super()._read_verified_entry(entry)
        snapshot = self.rev.root, self.rev.sha
        return _verified_source_bytes.read(snapshot, entry, self._read_blob)

    def locate(self, *paths):
        missing = {path for path in paths if path not in self.entries
                   and (not self.scope or path.startswith(self.scope + "/"))}
        if not missing:
            return
        cfg = self.rev.config
        snapshot = (self.rev.root, self.rev.sha, cfg.max_file_bytes,
                    frozenset(cfg.ignore_dirs), frozenset(cfg.ignore_names), frozenset(cfg.ignore_exts))
        pending = []
        with _source_membership_lock:
            for path in missing:
                key = (snapshot, path)
                if key not in _source_membership:
                    pending.append(path)
                else:
                    self.entries[path] = _source_membership[key]
                    _source_membership.move_to_end(key)
        if not pending:
            return
        super().locate(*pending)
        with _source_membership_lock:
            for path in pending:
                if path in self.entries:
                    key = (snapshot, path)
                    _source_membership[key] = self.entries[path]
                    _source_membership.move_to_end(key)
            while len(_source_membership) > _SOURCE_MEMBERSHIP_LIMIT:
                _source_membership.popitem(last=False)

    def prepare(self, paths):
        file = requested_file(self.rev)
        eligible = sorted(
            {p for p in paths if (file is None or p == file)
             and (not self.scope or p.startswith(self.scope + "/"))}
        )
        if len(eligible) < 2:
            return  # Single-file queries retain the direct reader.
        self.locate(*eligible)
        entries = [self.entries[p] for p in eligible if self.entries.get(p) and p not in self.verified]
        if not entries:
            return
        if self._batch_lifetime is not None and self._batch_read is None:
            self._batch_lifetime.enter_context(self.batch_blobs())
        with self.batch_blobs():
            for entry in entries:
                self.verified[entry.path] = (entry, self._read_verified_entry(entry))
