"""Jira Data Center-compatible loopback API for project ATL."""
import re


def config(url):
    return dict(JIRA_URL=url, JIRA_PERSONAL_TOKEN='test-token',
                NO_PROXY='127.0.0.1,localhost', JIRA_TIMEOUT='8', TZ='UTC',
                TOOLSETS='all')


PROJECT = dict(key='ATL', id='10000', name='Atlas', projectTypeKey='software',
               description='Atlas application engineering', style='classic', archived=False)
PEOPLE = {'rchen': 'Rina Chen', 'odavis': 'Owen Davis', 'srao': 'Sana Rao',
          'jpark': 'Jules Park'}
# Summary, assignee, priority, status, due date, description, and discussion.
TICKETS = {
    'ATL-11': ('Prevent duplicate checkout submissions', 'rchen', 'Highest', 'In Progress',
               '2025-01-17',
               'A timeout can leave the checkout button enabled while the first request is pending. '
               'Reuse the order token on retries and verify that only one order is recorded.',
               [('srao', 'I reproduced the duplicate order on staging by retrying after a timeout.'),
                ('rchen', 'The token fix is in review. I still need a mobile regression run before release.')]),
    'ATL-12': ('Refresh search results after catalog updates', 'odavis', 'High', 'To Do',
               '2025-01-21',
               'The search index can lag behind product edits by twenty minutes. '
               'Reduce the delay to under two minutes and add a freshness check.',
               [('rchen', 'Catalog updates are visible immediately on product detail pages.'),
                ('odavis', 'Waiting on a staging index snapshot before testing the new refresh interval.')]),
    'ATL-13': ('Correct rounding on monthly billing statements', 'srao', 'Medium', 'Done',
               '2025-01-16',
               'Some billing statements with fractional discounts show a one-cent discrepancy. '
               'Round each discounted line item before summing the invoice.',
               [('odavis', 'Added coverage for mixed discounts and tax rates.'),
                ('srao', 'Reconciled all sample statements against the ledger. The fix is in production.')]),
}
FIELDS = dict(summary='Summary', description='Description', status='Status', priority='Priority',
              duedate='Due Date', assignee='Assignee', reporter='Reporter', project='Project',
              issuetype='Issue Type', comment='Comment', created='Created', updated='Updated',
              resolutiondate='Resolved', resolution='Resolution', labels='Labels')
PRIORITIES = ['Highest', 'High', 'Medium', 'Low', 'Lowest']
STATUSES = ['To Do', 'In Progress', 'Done']


def _user(name):
    return dict(name=name, key=name, displayName=PEOPLE[name], emailAddress=name+'@example.test',
                active=True, timeZone='UTC')


def _comment(cid, name, text, ts):
    return dict(id=str(cid), author=_user(name), updateAuthor=_user(name), body=text,
                created=ts, updated=ts)


def _seed():
    issues = {}
    for key, (title, owner, priority, status, due, description, discussion) in TICKETS.items():
        sid = STATUSES.index(status)
        num = int(key.split('-')[1])
        comments = [_comment(1000*num+i, name, text, f'2025-01-{13+i}T{num}:30:00.000+0000')
                    for i, (name,text) in enumerate(discussion)]
        fields = dict(project=PROJECT, summary=title, description=description,
                      issuetype={'id':'10001', 'name':'Bug', 'subtask':False},
                      assignee=_user(owner), reporter=_user('jpark'),
                      priority=dict(id=str(PRIORITIES.index(priority)+1), name=priority),
                      status=dict(name=status, id=str(10+sid), statusCategory=dict(
                          id=[2,4,3][sid], key=['new','indeterminate','done'][sid], name=status)),
                      created=f'2025-01-10T{num}:00:00.000+0000',
                      updated=comments[-1]['created'], duedate=due,
                      resolution={'id':'1','name':'Fixed'} if sid==2 else None,
                      resolutiondate=comments[-1]['created'] if sid==2 else None,
                      comment=dict(comments=comments, total=len(comments), startAt=0, maxResults=50),
                      labels=[], versions=[])
        issues[key] = dict(key=key, id=str(10000+num), fields=fields)
    return issues


def _values(issue, field):
    f = issue['fields']
    k = field.strip('"').lower().replace(' ', '')
    if k in ('key','issuekey','issue','id'):
        return [issue['key'],issue['id']]
    if k == 'statuscategory':
        return [f['status']['statusCategory']['name']]
    if k in ('text','comment','comments'):
        values = [c['body'] for c in f['comment']['comments']]
        return values + [f['summary'],f['description']] if k == 'text' else values
    if k == 'resolution' and not f[k]:
        return ['','Unresolved']
    val = f.get({'due':'duedate','type':'issuetype','title':'summary','resolved':'resolutiondate'}.get(k,k))
    if isinstance(val, dict):
        return [val[x] for x in ('name','key','displayName','emailAddress','id') if x in val]
    if isinstance(val, list):
        return val or ['']
    return [val or '']


def _matches(issue, clause):
    clause = clause.strip()
    if not clause:
        return True
    # Split only at top-level logical operators, preserving quoted strings and IN lists.
    depth, splits = 0, {'and': [], 'or': []}
    for token in re.finditer(r'''"[^"]*"|'[^']*'|[()]|\b(?:and|or)\b''', clause, re.I):
        word = token[0].lower()
        if word == '(': depth += 1
        elif word == ')': depth -= 1
        elif not depth and word in splits: splits[word].append(token)
    for name, combine in [('or', any), ('and', all)]:
        if splits[name]:
            token = splits[name][0]
            return combine(_matches(issue, part) for part in (clause[:token.start()],clause[token.end():]))
    if clause.startswith('(') and clause.endswith(')'):
        return _matches(issue, clause[1:-1])
    m = re.fullmatch(r'("[^"]+"|\w+)\s*(not\s+in|is\s+not|in|is|!=|!~|>=|<=|=|~|<|>)\s*(.+)', clause, re.I)
    if not m:
        raise ValueError('Unsupported JQL clause: '+clause)
    vals = [s.lower() for s in _values(issue,m[1])]
    op = ' '.join(m[2].lower().split())
    raw = m[3].strip().lower()
    if raw == 'currentuser()': raw = 'jpark'
    wants = [v.strip().strip('"\'').strip('*') for v in raw.strip('()').split(',')]
    if wants in (['empty'], ['null']): wants = ['']
    if op in ('~','!~'):
        ok = any(w in v for v in vals for w in wants)
    elif op in ('<','>','<=','>='):
        a,b = vals[0],wants[0]
        if m[1].lower() == 'priority':
            a,b = -PRIORITIES.index(a.title()),-PRIORITIES.index(b.title())
        ok = {'<':a<b,'>':a>b,'<=':a<=b,'>=':a>=b}[op]
    else:
        ok = bool(set(vals).intersection(wants))
    return not ok if op in ('!=','!~','not in','is not') else ok


def _search(issues, params):
    jql = re.split(r'\border\s+by\s+',params.get('jql',''),maxsplit=1,flags=re.I)
    items = [v for v in issues.values() if _matches(v,jql[0])]
    if len(jql)>1:
        for ordering in reversed(jql[1].split(',')):
            field = re.sub(r'\s+(asc|desc)$','',ordering.strip(),flags=re.I)
            def by(row):
                v = _values(row,field)[0]
                return -PRIORITIES.index(v) if field.lower()=='priority' else v
            items.sort(key=by,reverse=ordering.lower().strip().endswith(' desc'))
    start, limit = int(params.get('startAt',0)), int(params.get('maxResults',50))
    return dict(total=len(items), startAt=start, maxResults=limit, issues=items[start:start+limit])


def handle(method, path, q, body, state):
    if 'issues' not in state:
        state.update(issues=_seed(),next_comment=14000)
    issues = state['issues']
    path = re.sub(r'^.*?/rest/api/(?:2|3|latest)/','',path.rstrip('/'))
    body = body if isinstance(body,dict) else {}
    if path in ('search','search/jql') and method in ('GET','POST'):
        try:
            return _search(issues,{**q,**body})
        except ValueError as e:
            return 400, {'errorMessages':[str(e)]}
    if method == 'GET':
        if path == 'myself': return _user('jpark')
        if path == 'project': return [PROJECT]
        if path == 'project/ATL': return PROJECT
        if path == 'field':
            return [dict(id=k,name=v,custom=False,searchable=True,clauseNames=[k],
                         schema=dict(system=k,type='date' if k=='duedate' else 'string'))
                    for k,v in FIELDS.items()]
        if path in ('user','user/search'):
            query = next((q[k] for k in ('username','query','key','accountId') if q.get(k)),'')
            users = [_user(n) for n in PEOPLE if query.lower() in str(_user(n)).lower()]
            if path=='user/search': return users
            if users: return users[0]
    m = re.fullmatch(r'issue/([^/]+)(/comment)?',path)
    if m:
        key = m[1].upper()
        issue = issues.get(key) or next((i for i in issues.values() if i['id']==key),None)
        if not issue:
            return 404, {'errorMessages':['Issue does not exist or you do not have permission to see it.']}
        f = issue['fields']
        discussion = f['comment']
        if method == 'GET':
            if m[2]: return discussion
            return {**issue, 'changelog':{'startAt':0,'maxResults':0,'total':0,'histories':[]}}
        if method == 'POST' and m[2]:
            text = body.get('body','')
            if not isinstance(text,str) or not text.strip():
                return 400, {'errorMessages':['Comment body cannot be empty.']}
            cid = state['next_comment']
            ts = f'2025-01-15T15:{(cid-14000)//60:02d}:{(cid-14000)%60:02d}.000+0000'
            comment = _comment(cid,'jpark',text,ts)
            if body.get('visibility'): comment['visibility'] = body['visibility']
            discussion['comments'].append(comment)
            discussion['total'] += 1
            state['next_comment'] += 1
            f['updated'] = ts
            return 201, comment
    return 404, {'errorMessages':['Resource not found.']}
