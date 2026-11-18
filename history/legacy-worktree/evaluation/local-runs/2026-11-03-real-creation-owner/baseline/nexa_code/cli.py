from lab_memory_mcp.cli import run
from lab_memory_mcp.mcp_server import McpServer


def main():
    run("nexa-code", "Nexa_Code")


def serve():
    McpServer(identity="Nexa_Code").serve_stdio()
