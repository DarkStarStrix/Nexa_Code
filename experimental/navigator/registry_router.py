"""Route one serial MCP connection to two independent managed registries."""

import os
import stat
import subprocess

from nexa_code.config import CodeConfig, load_config
from nexa_code.mcp_server import McpServer
from nexa_code.repository import Revision
from nexa_code.workspace import workspace_revision

from experimental.local_storage import check_path
from .connect_protocol import serve
from .context import ContextNavigator
from .managed import ManagedServer


def _roots(config):
    # Pin checkout identities, not HEADs. A linked checkout has a .git file.
    roots = []
    for source in config.sources:
        root = source.path.resolve()
        marker = None
        try:
            info = (root / ".git").stat()
        except FileNotFoundError:
            pass
        else:
            marker = (info.st_dev, info.st_ino)
            if stat.S_ISREG(info.st_mode):
                marker += (info.st_ctime_ns,)
        roots.append((root, marker))
    return roots


class RegistryRouter(McpServer):
    def __init__(self, root, registry, config, additional):
        super().__init__(config)
        additional = additional.expanduser().absolute()
        check_path(additional)
        self.paths = (registry, additional)
        configs = (config, load_config(additional))
        self.roots = [_roots(cfg) for cfg in configs]
        # A second name for the same Git store would bypass its first policy,
        # even if the two registered paths are different linked worktrees.
        names, stores = set(), set()
        for cfg, roots in zip(configs, self.roots):
            for source, (store, marker) in zip(cfg.sources, roots):
                if marker is not None:
                    rev = Revision.at_head(cfg, source.name)
                    common = rev.git("rev-parse", "--git-common-dir").removesuffix(
                        b"\n"
                    )
                    store = (rev.root / os.fsdecode(common)).resolve(strict=True)
                if source.name in names or store in stores:
                    raise ValueError("Ambiguous repository name or Git store")
                names.add(source.name)
                stores.add(store)
        self.servers = [ManagedServer(root, cfg, route=True) for cfg in configs]

    def _serve_stdio(self):
        serve(self)

    def close(self):
        try:
            self.servers[0].close()
        finally:
            self.servers[1].close()

    def _current(self):
        # Check both policies before routing, including session continuations.
        try:
            for path, server, roots in zip(self.paths, self.servers, self.roots):
                check_path(path)
                if load_config(path) != server.config or _roots(server.config) != roots:
                    return False
        except (ValueError, OSError, RuntimeError, AttributeError):
            return False
        return True

    def _owners(self, name, args):
        if not isinstance(args, dict):
            return
        tokens = args.keys() & {"session", "resume"}
        if tokens:
            if len(tokens) != 1 or args.keys() & {"repo", "workspace", "sha", "scope"}:
                return
            key = tokens.pop()
            for server in self.servers:
                handles = server.sessions if key == "session" else server.pending
                if isinstance(args[key], str) and args[key] in handles:
                    yield server
            return
        if "repo" in args:
            # The owner still validates any explicit workspace against this name.
            for server in self.servers:
                if any(s.name == args["repo"] for s in server.config.sources):
                    yield server
            return
        if "workspace" not in args:
            if name == "discover":
                # Only legacy discovery can default outside a registered cwd.
                matches = [
                    server
                    for server in self.servers
                    if workspace_revision(server.config, None, None)[0] is not None
                ]
                if not matches and self.config.default_repo:
                    matches.append(self.servers[0])
                yield from matches
            return
        if not isinstance(args["workspace"], str):
            return
        for server in self.servers:
            try:
                workspace_revision(server.config, None, args["workspace"])
            except ValueError:
                continue
            else:
                yield server

    def handle(self, request):
        if (
            not isinstance(request, dict)
            or request.get("method") != "tools/call"
            or request.get("jsonrpc") != "2.0"
            or "id" not in request
            or not isinstance(request.get("params", {}), dict)
        ):
            return self.servers[0].handle(request)
        if not self._current():
            message = "Registry changed or unavailable. Restart the managed server."
        else:
            params = request.get("params", {})
            name = params.get("name")
            try:
                owners = list(self._owners(name, params.get("arguments")))
            except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
                owners = []
            if len(owners) == 1:
                return owners[0].handle(request)
            if name == "connect":
                # Preserve protocol errors without giving an unowned request
                # access to either registry or any session capabilities.
                return ContextNavigator(self.servers[0].root, CodeConfig()).handle(
                    request
                )
            message = "Unknown, conflicting or ambiguous repository or continuation."
        return self.result(
            request["id"], dict(isError=True, content=[dict(type="text", text=message)])
        )
