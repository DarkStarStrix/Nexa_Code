from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class AuthRef:
    kind: str
    value: str


@dataclass(frozen=True)
class ConnectorItem:
    external_id: str
    title: str
    path_hint: str
    checksum: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class ConnectorHealth:
    ok: bool
    connector: str
    authenticated: bool
    detail: str = ""


@dataclass(frozen=True)
class ConnectorFetchResult:
    item: ConnectorItem
    cached_path: Path
    changed: bool
    metadata: dict[str, str] = field(default_factory=dict)


class ConnectorProtocol(Protocol):
    name: str
    auth_ref: AuthRef | None

    def health(self) -> ConnectorHealth: ...

    def list_items(self) -> list[ConnectorItem]: ...

    def fetch_item(self, item: ConnectorItem, cache_root: Path) -> ConnectorFetchResult: ...
