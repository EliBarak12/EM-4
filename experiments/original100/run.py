"""Run an upstream MCP subprocess behind EM-4 and a disposable loopback API."""
import asyncio,sys,json,os,threading,importlib,shutil,sqlite3,traceback,contextlib,hashlib
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qsl,unquote
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
ROOT=Path(__file__).resolve().parent
CAP=ROOT.parent/'EM-4/capture' if (ROOT.parent/'EM-4').exists() else ROOT.parents[1]/'capture'
BIN=dict(slack='mcp-server-slack',github='mcp-server-github',gitlab='mcp-gitlab',notion='notion-mcp-server',
         linear='mcp-linear',supabase='mcp-server-supabase',shopify='shopify-mcp',stripe='mcp',
         aws='awslabs.cloudwatch-mcp-server',jira='mcp-atlassian')
def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=1)+'\n')
def read(path):
    return json.loads(path.read_text())
def sha(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
@contextlib.contextmanager
def host(mod,folder):
    file=folder/'state.json'
    state=read(file) if file.exists() else {}
    class API(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def dispatch(self):
            u=urlsplit(self.path)
            q=dict(parse_qsl(u.query,keep_blank_values=True))
            if self.headers.get('x-amz-target'):q['_target']=self.headers['x-amz-target']
            if self.headers.get("Transfer-Encoding","").lower()=="chunked":
                raw=bytearray()
                while (n:=int(self.rfile.readline().split(b";")[0],16)):
                    raw.extend(self.rfile.read(n))
                    self.rfile.read(2)
                self.rfile.readline()
                body=raw.decode()
            else:body=self.rfile.read(int(self.headers.get('Content-Length',0))).decode()
            if body:
                try:body=json.loads(body)
                except ValueError:
                    if '=' in body:body=dict(parse_qsl(body))
            else:body={}
            path=unquote(u.path)
            try:
                out=mod.handle(self.command,path,q,body,state)
                status,data=out if isinstance(out,tuple) else (200,out)
                save(file,state)
            except Exception as e:
                traceback.print_exc()
                status,data=500,{'error':str(e)}
            with (folder/'api.jsonl').open('a') as fp:
                print(json.dumps([self.command,path,q,body,status]),file=fp)
            raw=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.send_header('x-request-id','local-001')
            self.end_headers()
            self.wfile.write(raw)
        do_POST=do_PATCH=do_PUT=do_GET=do_DELETE=dispatch
    srv=ThreadingHTTPServer(('127.0.0.1',0),API)
    t=threading.Thread(target=srv.serve_forever,kwargs=dict(poll_interval=.03),daemon=True)
    t.start()
    try:yield 'http://127.0.0.1:'+str(srv.server_port)
    finally:
        srv.shutdown()
        srv.server_close()
async def session(s,work,folder):
    folder.mkdir(exist_ok=True,parents=True)
    mod=importlib.import_module('servers.'+s)
    db=folder/'capture.sqlite'
    with host(mod,folder) as url:
        env=dict(PYTHONPATH=str(CAP),FIXTURE_URL=url,MCP_CAPTURE_MAX_PAYLOAD='1000000',
                 MCP_CAPTURE_FLUSH_S='0.01',NO_PROXY='*',OPENBLAS_NUM_THREADS='1')
        env.update(mod.config(url))
        if s in ['aws','jira']:
            cmd=[str(ROOT/s/'bin'/BIN[s])]
        else:cmd=[shutil.which('node'),'--require',str(ROOT/'route.cjs'),str(ROOT/'runtime/node_modules/.bin'/BIN[s])]
        cmd+=mod.args(url) if hasattr(mod,'args') else getattr(mod,'ARGS',[])
        cfg=StdioServerParameters(command=sys.executable,args=['-m','mcp_capture','stdio','--sink','sqlite:///'+str(db),
            '--tenant','lab','--server-name',s,'--actor','test','--level','3','--',*cmd],env=env)
        with (folder/'stderr.log').open('a') as log:
            async with stdio_client(cfg,errlog=log) as pipe:
                async with ClientSession(*pipe) as client:
                    init=await asyncio.wait_for(client.initialize(),45)
                    cat=[]
                    cursor=None
                    while True:
                        page=await client.list_tools(cursor=cursor)
                        cat.extend(t.model_dump(by_alias=True,exclude_none=True) for t in page.tools)
                        cursor=page.nextCursor
                        if not cursor:break
                    assert cat and len(set(t['name'] for t in cat))==len(cat)
                    save(folder/'catalog.json',cat)
                    save(folder/'server.json',init.serverInfo.model_dump(exclude_none=True))
                    results=[]
                    for name,args in work:
                        assert name in [t['name'] for t in cat],name
                        r=await asyncio.wait_for(client.call_tool(name,args),60)
                        results.append(r.model_dump(by_alias=True,exclude_none=True,mode='json'))
                    await asyncio.sleep(.12)
        if work:
            with (folder/'actions.jsonl').open('a') as fp:
                for a,r in zip(work,results): print(json.dumps([a,r],ensure_ascii=False),file=fp)
        return results if work else [t['name'] for t in cat]

async def batch(s,jobs,root):
    sem=asyncio.Semaphore(3 if s not in ('aws','jira') else 2)
    async def run(k,v):
        async with sem:
            return k,await session(s,v,root/k)
    return dict(await asyncio.gather(*(run(k,v) for k,v in jobs.items())))

if __name__=='__main__':
    s=sys.argv[1]
    test=len(sys.argv)<3 or sys.argv[2]=='test'
    jobs=json.load(sys.stdin)
    root=ROOT/('smoke' if test else 'runs')/s
    print(json.dumps(asyncio.run(batch(s,jobs,root)),ensure_ascii=False,indent=1))
