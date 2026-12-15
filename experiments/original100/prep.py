from run import *
async def prepare(s):
    p=ROOT/'operators'/s
    p.mkdir(exist_ok=True,parents=True)
    questions=read(ROOT/'truth'/f'{s}.json')
    assert len(questions)==10 and all(len(c['criteria'])==3 for c in questions)
    save(p/'questions.json',{str(i):c['prompt'] for i,c in enumerate(questions,1)})
    await session(s,[],p)
    print(s,len(read(p/'catalog.json')),flush=True)
if __name__=='__main__':asyncio.run(prepare(sys.argv[1]))
