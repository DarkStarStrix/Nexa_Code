"""Run each experimental backend behind the unchanged single-tool MCP schema."""
import argparse,functools,socket
p=argparse.ArgumentParser();p.add_argument('--approach',choices=['A','B','C'],required=True);args=p.parse_args()
import nexa_code.service as service
if args.approach=='C':
 from local_semantic import LocalSemantic
 from nexa_code.source_search import source_search
 service.source_search=functools.partial(source_search,semantic=LocalSemantic())
from nexa_code.mcp_server import McpServer
def deny(*args,**kwargs):raise RuntimeError('Network prohibited during MCP experiment')
socket.socket.connect=deny;socket.create_connection=deny
McpServer().serve_stdio()
