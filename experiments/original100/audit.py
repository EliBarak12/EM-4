"""Audit input separation, model and judge coverage and paired captures."""
from grade import *
import csv
from collections import Counter, defaultdict
SERVICES=dict(slack='Slack',linear='Linear',notion='Notion',github='GitHub',gitlab='GitLab',jira='Jira',
              aws='AWS CloudWatch',shopify='Shopify',stripe='Stripe',supabase='Supabase')
def audit():
    records=[]
    for s in SERVICES:
        src=ROOT/'operators'/s
        catalog=read(src/'catalog.json')
        original=read(ROOT/'truth'/(s+'.json'))
        questions=read(src/'questions.json')
        answers=read(src/'answers.json')
        out=ROOT/'engine'/s
        results=read(out/'results.json')
        packet=read(out/'packet.json')
        proposals=read(out/'responses.json')
        assert set(proposals)==set(packet['events'])
        for key,(tag,events) in packet['events'].items():
            p=packet['prefixes'][tag]+'\nPrior result matches\n'+events
            assert sha(p)[:20]==key
            assert not any(q in p for q in questions.values())
        judge=ROOT/'judges'/s
        inputs,mapping,grades=[read(judge/f'{k}.json') for k in ('input','map','grades')]
        assert set(inputs)==set(grades)
        assert set(questions)==set(answers)==set(results)==set(mapping)=={str(k) for k in range(1,11)}
        assert len(original)==len({x['prompt'] for x in original})==10
        groups=defaultdict(list)
        for i,r in results.items():groups[clean(r['runs']['calls'])].append(i)
        for i,r in results.items():
            truth=original[int(i)-1]
            assert questions[i]==truth['prompt'] and len(truth['criteria'])==3
            assert clean(r['runs']['calls'])==clean(r['replay']['calls'])
            assert answers[i]['answer'] and answers[i]['status'] in ['partial','ok','blocked']
            twins=[n for n in groups[clean(r['runs']['calls'])] if n!=i]
            for mode in ['runs','replay']:
                u=r[mode]
                t=u['turns']
                calls=u['calls']
                assert calls and len(calls)==sum(x['n_calls'] for x in t)
                assert all(x['formula']=='intent_v2' and x['intent_status'] in ['likely','unknown'] for x in t)
                assert all(x['tool'] in {y['name'] for y in catalog} for x in calls)
                assert set(u['proposals']).issubset(proposals)
                view=dict(**truth,goals=[x['intent'] for x in t if x['intent']],tentative=[p['claim'] for x in t for p in x['possible_requirements']])
                key=mapping[i][mode]
                assert inputs[key]==view
                g=grades[key]
                assert all(isinstance(g[f],bool) for f in ('match','extra','tentative_extra'))
                assert all(re.fullmatch('1?2?3?',g[f]) for f in ['goals','combined'])
                assert set(g['goals'])<=set(g['combined'])
                if not view['goals']:assert not(g['goals'] or g['extra'] or g['match'])
                if not view['tentative']:assert not g['tentative_extra'] and g['goals']==g['combined']
                records.append(dict(service=s,case=i,mode=mode,**truth,answer=answers[i]['answer'],status=answers[i]['status'],
                    catalog=len(catalog),tools=[c['tool'] for c in calls],errors=sum(x['error'] for x in calls),
                    twins=twins,identical=r['same'],decisions=[x['reason_code'] for x in t],
                    goal=view['goals'],claims=view['tentative'],**g))
    return records

def summary(d):
    return dict(n=len(d),calls=sum(len(x['tools']) for x in d),ok=sum(x['status']=='ok' for x in d),
        likely=sum(bool(x['goal']) for x in d),match=sum(x['match'] for x in d),extras=sum(x['extra'] for x in d),
        hits=sum(len(x['goals']) for x in d),incl=sum(len(x['combined']) for x in d),
        full=sum(x['combined']=='123' for x in d),tentative_extras=sum(x['tentative_extra'] for x in d),
        clean=sum(x['combined']=='123' and not (x['extra'] or x['tentative_extra']) for x in d),
        any_claim=sum(bool(x['claims']) for x in d),collide=sum(bool(x['twins']) for x in d),
        unknown_collision=sum(bool(x['twins']) and not x['goal'] for x in d),
        errors=sum(x['errors'] for x in d))
def csvout(data,p):
    with open(p,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        for x in data:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in x.items()})
if __name__=='__main__':
    data=audit()
    for mode in ['runs','replay']:
        d=[x for x in data if x['mode']==mode]
        print(mode,summary(d))
        print(Counter(z for x in d for z in x['decisions']))
        for s in SERVICES:
            group=[x for x in d if x['service']==s]
            print(s,*(summary(group)[k] for k in ['calls','likely','match','incl','tentative_extras','clean']))
    if len(sys.argv)>1:csvout(data,sys.argv[1])
