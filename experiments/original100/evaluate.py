"""Export exact production prompts, then analyze using frozen blind proposals."""
from run import *
import tempfile,collections
sys.path.insert(0,str(CAP))
from mcp_capture import insight as I
from mcp_capture.recognition import INSTRUCTION
def lines(p):return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
def sink(p):return 'sqlite:///'+str(p)
def snap(db):
    store=I.Store(sink(db),read_only=True)
    calls=store.calls(None,None,None)
    ts=[dict(tool=c.tool,args=c.args,result=c.result,error=c.is_error) for c in calls]
    cat=store.catalog('lab',calls[0].server,calls[0].ts) if calls else []
    store.db.close()
    return ts,cat
async def replay(s):
    jobs={}
    for j in range(1,11):
        i=str(j)
        folder=ROOT/'runs'/s/i
        actions=lines(folder/'actions.jsonl')
        if not actions:continue
        jobs[i]=[a for a,r in actions]
        calls,cat=snap(folder/'capture.sqlite')
        assert [c['tool'] for c in calls]==[a[0] for a,r in actions]
        assert set(t['name'] for t in cat)==set(t['name'] for t in read(ROOT/'operators'/s/'catalog.json'))
    folder=ROOT/'replay'/s
    if folder.exists():raise ValueError('use a new replay directory')
    await batch(s,jobs,folder)
async def run(s,score):
    base=ROOT/'engine'/s
    base.mkdir(parents=True,exist_ok=True)
    requests={}
    answers=read(base/'responses.json') if score else {}
    rows={}
    catalog=read(ROOT/'operators'/s/'catalog.json')
    for j in range(1,11):
        i=str(j)
        row=rows[i]={}
        for mode in ['runs','replay']:
            path=ROOT/mode/s/i
            db=path/'capture.sqlite'
            if not db.exists():
                row[mode]={'calls':[],'turns':[],'proposals':[]}
                continue
            ts,cat=snap(db)
            assert len(cat)==len(catalog), (s,i,len(cat),len(catalog))
            assert all(not c['error'] or isinstance(c['error'],bool) for c in ts)
            refs=[]
            async def propose(p):
                assert p.startswith(INSTRUCTION+'\nCatalog\n')
                k=sha(p)[:20]
                assert requests.setdefault(k,p)==p
                refs.append(k)
                if not score:return None
                return I.parse(json.dumps(answers[k]))
            with tempfile.TemporaryDirectory() as tmp:
                copied=Path(tmp)/'copy.db'
                with sqlite3.connect(db) as old,sqlite3.connect(copied) as new:old.backup(new)
                stats=await I.analyze(sink(copied),llm_fn=propose,model="codex-blind-proposals",concurrency=1)
                with sqlite3.connect(copied) as c:
                    c.row_factory=sqlite3.Row
                    turns=[dict(t) for t in c.execute('select * from mcp_intents order by turn_index')]
                for t in turns:
                    for col in I.JSON_COLS:
                        if col in t and isinstance(t[col],str):t[col]=json.loads(t[col])
                    t.pop('created_at')
                    # Compare the original schema while checking the new activity fields separately.
                    assert len(t['tool_names']) == t['n_calls'] and t['category']
                    assert isinstance(t['unknowns'], list)
                    for added in ('category', 'tool_names', 'unknowns'): t.pop(added)
                if score:assert not stats['failed'] and sum(t['n_calls'] for t in turns)==len(ts),(s,i,refs,stats)
                row[mode]=dict(calls=ts,turns=turns,proposals=refs,stats=stats)
        row['same']=row['runs']['calls']==row['replay']['calls']
    if score:
        assert set(answers)==set(requests)
        save(base/'results.json',rows)
    else:
        packets={}
        prefixes={}
        for k,p in requests.items():
            prefix,events=p.split('\nPrior result matches\n',1)
            tag=sha(prefix)[:12]
            prefixes[tag]=prefix
            packets[k]=[tag,events]
        save(base/'packet.json',dict(prefixes=prefixes,events=packets))
    print(s,'calls',sum(len(v['runs']['calls']) for v in rows.values()),'prompts',len(requests),'same',sum(v['same'] for v in rows.values()),'decisions',collections.Counter(t['reason_code'] for v in rows.values() for t in v['replay']['turns']),flush=True)
if __name__=='__main__':
    for s in sys.argv[2:]:
        if sys.argv[1]=='replay':asyncio.run(replay(s))
        asyncio.run(run(s,sys.argv[1]=='score'))
