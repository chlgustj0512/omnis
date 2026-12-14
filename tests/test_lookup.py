"""Development data only, no inference. The old gate and revision controls remain in force."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import trial_lookup as t
from trial_lookup import v,value_menu

def check():
    lookup={"tool":"list"}
    read={"tool":"uses"}
    attempt=dict(tool="edit",site=1,old="대기",new="시작")
    baseline=[dict(role="system",content=v.PROMPT),dict(role="user",content='{"값목록":[{"site":1}]}')]
    initial=value_menu.schema(baseline)
    assert initial["oneOf"]==[v.SCHEMA["oneOf"][0],v.SCHEMA["oneOf"][2]]
    assert value_menu.schema(baseline,after_lookup=False)==v.SCHEMA
    def pair(a,b):
        return [dict(role="assistant",content=json.dumps(a)),dict(role="user",content=json.dumps(b))]
    ok={"값목록":[dict(site=1)]}
    for action,result in [(lookup,{}),(lookup,{"값목록":[]}), (read,{"값목록":[dict(site=True)]}),
                          (attempt,ok),({"tool":"source"},ok),(lookup,dict(ok,error="E_REVISION"))]:
        assert value_menu.schema(baseline+pair(action,result))==initial
    for action in (lookup,read):assert value_menu.schema(baseline+pair(action,ok))==v.SCHEMA
    # A forged reply can still be rejected by the actual editor, without schema support.
    s=v.Session(t.EXE,t.prev.DEMO)
    try:s.propose(1,"대기","시작")
    except v.Reject as ex:assert str(ex)=="E_SITE"
    else:raise AssertionError()
    f=t.prev.BASE/"0"
    p=t.read(t.prev.PROJECTS)["projects"][0]
    case=t.read(t.prev.SUITE)["cases"][0]
    runs=[]
    for after in (False,True):
        history=[]
        def fetch(messages,schema,j):
            history.append(value_menu.schema(messages,after_lookup=after))
            if j==0:command=lookup
            else:
                listing=json.loads(messages[-1]["content"])
                assert "현재출력" in listing
                site=next(r for r in listing["값목록"] if p["entries"][case["side"]] in r["사용처"])
                command=dict(tool="edit",site=site["site"],old=p["old"],new=case["new"])
            return dict(input=1,output=1,answer=json.dumps(command,ensure_ascii=False))
        with TemporaryDirectory(dir=t.ROOT/"tmp") as folder:
            run=t.execute(f,Path(folder),p,case,"split",fetch)
        assert history==[initial if after else v.SCHEMA,v.SCHEMA] and run["verdict"]["complete"]
        del run["stats"]["ms"]
        runs.append(run)
    assert runs[0]==runs[1]
    return dict(sameAfterList=True,invalidLookups=6,independentRejection="E_SITE",modelCalls=0)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(check())
