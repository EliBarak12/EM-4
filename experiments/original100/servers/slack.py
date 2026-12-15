def config(url):
    return dict(SLACK_BOT_TOKEN="xoxb-fixture",SLACK_TEAM_ID="T01")

def handle(method,path,q,b,state):
    op=path.split('/')[-1]
    users=[dict(id='U0'+str(i),name=n.lower(),profile=dict(display_name=n,real_name=n)) for i,n in enumerate(['Rin','Dana','Noa'],1)]
    channels=[dict(id='C01',name='launch'),dict(id='C02',name='support')]
    def msg(i,u,t,**kw):
        return dict(type='message',user='U0'+str(u),ts=str(1770101000+i*120)+'.000001',text=t,**kw)
    history=state.setdefault('history',{
     'C01':[msg(4,3,'Launch checklist: verify login, test payments, send announcement. Dana owns the checklist.',reply_count=1,reactions=[dict(name='eyes',count=1,users=['U01'])]),
            msg(1,1,'Launch date confirmed for February 10 at 09:00 UTC. Noa owns the rollout.',reply_count=2,reactions=[dict(name='rocket',count=2,users=['U02','U03'])])],
     'C02':[msg(3,2,'Support rota: Rin takes 08:00–12:00 UTC and Noa takes 12:00–16:00 UTC.',reply_count=1,reactions=[dict(name='thumbsup',count=1,users=['U03'])])]})
    replies=state.setdefault('replies',{history['C01'][0]['ts']:[msg(5,2,'Login and payment checks are complete. Announcement pending.')],
        history['C01'][1]['ts']:[msg(2,2,'Is this UTC?'),msg(6,1,'Yes, 09:00 UTC on February 10.')],
        history['C02'][0]['ts']:[msg(7,3,'Confirmed my afternoon shift.')]})
    channel=q.get('channel',b.get('channel'))
    if op=='conversations.list':return dict(ok=True,channels=channels,response_metadata=dict(next_cursor=''))
    if op=='conversations.history':return dict(ok=True,messages=history[channel][:int(q.get('limit',100))],has_more=False)
    if op=='conversations.replies':return dict(ok=True,messages=[x for x in history[channel] if x['ts']==q['ts']]+replies[q['ts']],has_more=False)
    if op=='users.list':return dict(ok=True,members=users)
    if op=='users.profile.get':return dict(ok=True,profile=next(x['profile'] for x in users if x['id']==q['user']))
    if op=='chat.postMessage':
        m=msg(10,1,b['text'])
        if 'thread_ts' in b:replies[b['thread_ts']].append(m)
        else:history[channel].insert(0,m)
        return dict(ok=True,channel=channel,message=m,ts=m['ts'])
    return 404,dict(ok=False,error='unsupported')
