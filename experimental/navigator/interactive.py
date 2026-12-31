"""Seven-tool stdio server with session-bound decision checks."""

from . import checked_mcp
from .context import ContextNavigator, main

DEFAULT = 16384


class InteractiveServer(ContextNavigator):
    def call(self, name, arguments):
        if (
            name == "discover"
            and isinstance(arguments, dict)
            and "session" not in arguments
        ):
            arguments = dict(arguments)
            arguments.setdefault("max_bytes", DEFAULT)
        if name == "check_decision":
            return checked_mcp.check(self.sessions, arguments)
        data = super().call(name, arguments)
        if name in ("discover", "inspect") and data.get("session") in self.sessions:
            checked_mcp.remember(self.sessions[data["session"]], name, arguments, data)
        return data

    def handle(self, request):
        reply = super().handle(request)
        if not isinstance(request, dict) or not reply:
            return reply
        if request.get("method") == "tools/list" and "result" in reply:
            reply["result"]["tools"].append(checked_mcp.TOOL)
            for tool in reply["result"]["tools"]:
                if tool["name"] == "discover":
                    field = tool["inputSchema"]["properties"]["max_bytes"]
                    field.update(
                        default=DEFAULT,
                        description="Total structured bytes per investigation. Defaults to 16384 on initial discovery. Omit on continuation.",
                    )
        if request.get("method") == "initialize" and "result" in reply:
            reply["result"]["serverInfo"]["version"] = "0.6.1"
            reply["result"]["instructions"] += (
                " For consequential source decisions use check_decision after directed discovery or inspect. "
                "Request labels with session alone, then send the packet and a draft with one outcome per requested fact. "
                "Review semantic support yourself and disclose gaps."
            )
            reply["result"]["instructions"] = reply["result"]["instructions"].replace(
                "context=[] and max_bytes.", "context=[] (max_bytes defaults to 16384)."
            )
        return reply


if __name__ == "__main__":
    main(InteractiveServer)
