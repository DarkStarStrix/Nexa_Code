"""Request-local batch verification; persistent index remains the source inventory.

No cross-request parsed state is trusted. Every query resolves its revision and
policy; every loaded Git blob is verified before parsing or publication.
"""

from .evidence import verified_blob
from .navigation import Query


class PreparedQuery(Query):
    def prepare(self, paths):
        eligible = sorted(
            {p for p in paths if not self.scope or p.startswith(self.scope + "/")}
        )
        if len(eligible) < 3:
            return  # Small queries retain the direct reader and its error contract.
        self.locate(*eligible)
        entries = [self.entries[p] for p in eligible if self.entries.get(p)]
        if not entries:
            return
        with self.rev.reader() as read:
            for entry in entries:
                data = verified_blob(read, entry)
                self.verified[entry.path] = (entry, data)
