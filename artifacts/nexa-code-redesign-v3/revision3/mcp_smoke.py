"""Actual one-tool stdio server for local integration checks."""
import json,socket
from dataclasses import replace
from pathlib import Path
from nexa_code.config import load_config,RegistrySource
from nexa_code.mcp_server import McpServer
root=Path(__file__).parent;dataset=json.loads((root/'cases.json').read_text());config=load_config();config=replace(config,code_index_path=Path('/tmp/nexa-redesign-v3/cache.sqlite'),sources=[*config.sources,RegistrySource('fixture',Path(dataset['repositories']['fixture']))])
def deny(*args,**kwargs):raise RuntimeError('Network prohibited')
socket.socket.connect=deny;socket.create_connection=deny
McpServer(config).serve_stdio()
