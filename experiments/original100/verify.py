"""Recompute both sets of model decisions on verbatim captured SQLite records."""
from audit import *
from zipfile import ZipFile, ZIP_DEFLATED

def freeze():
    with ZipFile(ROOT/'records.zip','w',ZIP_DEFLATED) as z:
        for mode in ('runs','replay'):
            for s in SERVICES:
                for n in range(1,11):
                    folder=ROOT/mode/s/str(n)
                    for name in ['capture.sqlite','actions.jsonl','api.jsonl']:
                        p=folder/name
                        if p.exists():z.write(p,str(p.relative_to(ROOT)))

def verify():
    data=audit()
    with tempfile.TemporaryDirectory() as tmp, ZipFile(ROOT/'records.zip') as z:
        lab=Path(tmp)
        z.extractall(lab)
        for s in SERVICES:
            src=ROOT/'engine'/s
            expected=read(src/'results.json')
            dest=lab/'engine'/s
            dest.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src/'responses.json',dest)
            (lab/'operators'/s).mkdir(parents=True,exist_ok=True)
            shutil.copy2(ROOT/'operators'/s/'catalog.json',lab/'operators'/s/'catalog.json')
            for mode in ['runs','replay']:
                for n in range(1,11):
                    d=lab/mode/s/str(n)
                    actions=lines(d/'actions.jsonl')
                    assert [a[0] for a,r in actions]==[x['tool'] for x in expected[str(n)][mode]['calls']]
                    assert all(not r.get('isError') for a,r in actions)
                    if mode=='runs':
                        assert [a for a,r in actions]==[a for a,r in lines(lab/'replay'/s/str(n)/'actions.jsonl')]
            import evaluate
            evaluate.ROOT=lab
            asyncio.run(evaluate.run(s,True))
            assert read(dest/'results.json')==expected
    for mode in ['runs','replay']:
        group=[x for x in data if x['mode']==mode]
        assert len(group)==100 and sum(len(x['tools']) for x in group)==225
        print(mode,summary(group))
if __name__=='__main__':
    verify()
