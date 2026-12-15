from evaluate import *
import re
def clean(calls):
    txt=json.dumps(calls,sort_keys=True)
    txt=re.sub(r'untrusted-data-[^<> ]+', 'untrusted-data-id',txt)
    return re.sub(r'http://\[PHONE:[0-9a-f]+\]:[0-9]+/browse/', 'local/browse/',txt)
def make(names):
    for s in names:
        root=ROOT/'judges'/s
        root.mkdir(exist_ok=True)
        data=read(ROOT/'engine'/s/'results.json')
        truth=read(ROOT/'truth'/(s+'.json'))
        mapping={}
        packet={}
        for i,r in data.items():
            mapping[i]={}
            if clean(r['runs']['calls'])!=clean(r['replay']['calls']):print('different:',s,i)
            for mode in ('runs','replay'):
                turns=r[mode]['turns']
                view=dict(**truth[int(i)-1],goals=[t['intent'] for t in turns if t['intent']],
                          tentative=[p['claim'] for t in turns for p in t['possible_requirements']])
                key=sha(view)[:16]
                packet[key]=view
                mapping[i][mode]=key
        save(root/'input.json',dict(sorted(packet.items())))
        save(root/'map.json',mapping)
        print(s,len(packet))
if __name__=='__main__':make(sys.argv[1:])
