def config(url):
    return dict(NOTION_TOKEN='ntn_example',BASE_URL=url)
def handle(method,path,q,b,state):
    def uid(i):return 'cb8996b4-474c-4da6-9b5d-'+str(i).zfill(12)
    def text(t):return [dict(type='text',text=dict(content=t),plain_text=t)]
    def ls(items):return dict(object='list',results=items,has_more=False,next_cursor=None)
    def block(i,txt):return dict(object='block',id=uid(30+i),has_children=False,type='paragraph',paragraph=dict(rich_text=text(txt),color='default'))
    names=['Harbor Plan','Harbor Budget','Harbor Risks']
    bodies=['Owner: Dana. Deadline: 2026-08-10. Cost estimate: USD 4500. Next action: approve layout.',
            'Owner: Rin. Deadline: 2026-08-04. Cost estimate: USD 6200. Next action: confirm quotes.',
            'Owner: Noa. Deadline: 2026-08-12. Cost estimate: USD 1300. Next action: review delays.']
    notes=state.setdefault('comments',[['Verify launch date.','Check the layout.'],['Please confirm vendor pricing.'],['Review delays with operations.']])
    pages=[dict(object='page',id=uid(i),url='https://example.invalid/'+uid(i),properties={'title':dict(type='title',title=text(n))},archived=False) for i,n in enumerate(names)]
    if path.endswith('/search'):return ls([p for i,p in enumerate(pages) if b.get('query','').lower() in names[i].lower()])
    for i,p in enumerate(pages):
        if p['id'].replace('-','') not in (path+str(q)+str(b.get('parent',{}))).replace('-',''):continue
        if '/comments' in path:
            if method=='POST':notes[i].append(''.join(t['text']['content'] for t in b['rich_text']))
            comments=[dict(object='comment',id=uid(100+i*10+j),parent=dict(page_id=p['id']),rich_text=text(t)) for j,t in enumerate(notes[i])]
            return comments[-1] if method=='POST' else ls(comments)
        if '/blocks/' in path:return ls([block(i,bodies[i])])
        if path.endswith('/markdown'):return dict(object='page_markdown',id=p['id'],markdown=bodies[i],truncated=False,unknown_block_ids=[])
        return p
    return 404,dict(object='error',code='object_not_found',message='Not found')
