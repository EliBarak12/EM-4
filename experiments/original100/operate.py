from run import *
s=sys.argv[1]
jobs=json.load(sys.stdin)
assert all(k in map(str,range(1,11)) and v for k,v in jobs.items())
data=asyncio.run(batch(s,jobs,ROOT/'runs'/s))
for k,results in data.items():
    print(k)
    for r in results:
        print('ERROR' if r.get('isError') else 'OK', ' '.join(c.get('text','') for c in r['content']))
