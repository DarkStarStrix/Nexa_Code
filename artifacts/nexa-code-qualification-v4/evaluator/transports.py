"""One local MCP endpoint, sequential JSON-RPC calls; no remote services or shell."""
import json,subprocess,threading,queue,time,urllib.request,urllib.parse,urllib.error

class MCPError(RuntimeError):
    def __init__(self,message,raw_response=None):
        super().__init__(message);self.raw_response=raw_response
class MCP:
    def __init__(self,config,timeout,stderr_path):
        self.config=config;self.timeout=timeout;self.next_id=0;self.proc=None;self.session=None;self.version='2025-11-25';self.events=[];self.stderr=None
        kind=config['transport']
        if kind=='mcp-stdio':
            command=config.get('command')
            if not isinstance(command,list) or not command or not all(isinstance(x,str) for x in command):raise ValueError('command must be a nonempty JSON string array')
            self.stderr=open(stderr_path,'wb')
            self.proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.stderr,bufsize=0)
            self.queue=queue.Queue()
            def reader():
                try:
                    for line in iter(self.proc.stdout.readline,b''):
                        self.queue.put(line)
                finally:self.queue.put(None)
            threading.Thread(target=reader,daemon=True).start()
        elif kind=='mcp-http':
            u=urllib.parse.urlparse(config.get('url',''))
            if u.scheme!='http' or u.hostname not in {'127.0.0.1','localhost','::1'} or u.username or u.password:
                raise ValueError('HTTP endpoint must be loopback HTTP with no embedded credentials')
            # Disable proxy environment routing of local query/source content.
            self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        else:raise ValueError('transport must be mcp-stdio or mcp-http')
    def initialize(self):
        r=self.call('initialize',dict(protocolVersion=self.version,capabilities={},clientInfo=dict(name='nexa-independent-v4-evaluator',version='1')))
        supported={'2024-11-05','2025-03-26','2025-06-18','2025-11-25'}
        if r.get('protocolVersion') not in supported:raise MCPError('Unsupported negotiated protocol: '+str(r.get('protocolVersion')))
        self.version=r['protocolVersion'];self.notify('notifications/initialized',{});return r
    def notify(self,method,params):return self._exchange(dict(jsonrpc='2.0',method=method,params=params),notification=True)
    def call(self,method,params):
        self.next_id+=1;req=dict(jsonrpc='2.0',id=self.next_id,method=method,params=params)
        reply=self._exchange(req)
        if 'error' in reply:raise MCPError(json.dumps(reply['error'],sort_keys=True),reply)
        if 'result' not in reply:raise MCPError('Missing JSON-RPC result')
        return reply['result']
    def _exchange(self,req,notification=False):
        if self.proc:
            self.proc.stdin.write(json.dumps(req,separators=(',',':')).encode()+b'\n');self.proc.stdin.flush()
            if notification:return None
            deadline=time.monotonic()+self.timeout
            while True:
                try:line=self.queue.get(timeout=max(0,deadline-time.monotonic()))
                except queue.Empty:raise MCPError('MCP stdio response timeout')
                if line is None:raise MCPError('MCP child exited before response')
                try:r=json.loads(line)
                except ValueError:raise MCPError('Non-JSON line on MCP stdout')
                if r.get('id')==req['id']:return r
                if 'method' in r and 'id' in r:
                    # No capabilities for server-originated requests were advertised.
                    self.proc.stdin.write(json.dumps(dict(jsonrpc='2.0',id=r['id'],error=dict(code=-32601,message='Evaluator does not support server requests'))).encode()+b'\n');self.proc.stdin.flush()
                self.events.append(r)
                if time.monotonic()>deadline:raise MCPError('MCP response deadline elapsed')
        headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','MCP-Protocol-Version':self.version}
        if self.session:headers['MCP-Session-Id']=self.session
        request=urllib.request.Request(self.config['url'],data=json.dumps(req).encode(),headers=headers,method='POST')
        with self.opener.open(request,timeout=self.timeout) as response:
            if response.headers.get('MCP-Session-Id'):self.session=response.headers['MCP-Session-Id']
            if notification:return None
            kind=response.headers.get('Content-Type','')
            if 'text/event-stream' in kind:
                block=[];deadline=time.monotonic()+self.timeout
                for line in response:
                    line=line.decode().rstrip('\r\n')
                    if not line:
                        if block:
                            r=json.loads('\n'.join(block));block=[]
                            if r.get('id')==req['id']:return r
                            self.events.append(r)
                    elif line.startswith('data:'):block.append(line[5:].lstrip())
                    if time.monotonic()>deadline:raise MCPError('MCP HTTP stream deadline elapsed')
                raise MCPError('MCP HTTP SSE closed without matching response')
            r=json.load(response)
            if r.get('id')!=req['id']:raise MCPError('MCP HTTP response ID mismatch')
            return r
    def close(self):
        if self.proc:
            try:self.proc.stdin.close();self.proc.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):
                self.proc.terminate()
                try:self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=2)
            self.proc.stdout.close()
        if self.stderr:self.stderr.close()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise MCPError('Redirects forbidden: evaluation data must remain on configured loopback endpoint')
