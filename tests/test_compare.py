"""Development-only interaction checks use an earlier project and scripted tool choices."""
import json,sys
from pathlib import Path
from tempfile import TemporaryDirectory
import trial_compare as t
from trial_compare import api

def refused(fn,reason):
    try:fn()
    except t.v.Reject as ex:assert str(ex)==reason,ex
    else:raise AssertionError(reason)

def check():
    sample=t.prev.BASE/"0"
    p=t.read(t.prev.PROJECTS)["projects"][0]
    c=t.read(t.prev.SUITE)["cases"][0]
    choices=["list","edit","inspect","edit","apply"]
    results=[]
    def fetch(messages,schema,i):
        op=choices[i]
        action={"tool":op}
        if op=="edit":
            rows=json.loads(messages[3]["content"])["값목록"]
            name="미리내::바탕" if i==1 else "종달::표지"
            item,=[entry for entry in rows if entry["함수"]==name]
            action.update(site=item["site"],old=item["값"],new="회송")
        return dict(input=1,output=1,answer=json.dumps(action))
    for arm in ("focus","split"):
        with TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
            trial=t.execute(t.EXE,sample,Path(tmp),p,c,arm,fetch)
            assert trial["verdict"]["complete"] and trial["stats"]["retries"]==1
            assert trial["stats"]["builds"]==(3 if arm=="focus" else 5)
            history=trial["history"]
            obs=history[2]["response"]
            assert len(obs["바뀜"])==2 and not obs["유지"]
            if arm=="split":
                assert all(history[1]["response"][k]==v for k,v in obs.items())
                final=history[3]["response"]
                assert final["바뀜"]==[["급행버스외부표지",'"운행"','"회송"']]
                assert final["유지"]==[["순환버스외부표지",'"운행"']]
            else:assert "바뀜" not in history[1]["response"]
            results.append(history[-1]["revision"])
    assert results[0]==results[1]
    for issue in ("candidate","stale","retry","closed"):
        with TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
            w=Path(tmp);source=w/"base.ons"
            source.write_bytes((sample/"app.ons").read_bytes())
            editor=api.ReviewCopy(t.EXE,source,w,True)
            run=editor.act
            apply=lambda:run({"tool":"apply"})
            refused(apply,"E_TOOL")
            items=run({"tool":"list"})["값목록"]
            act=dict(tool="edit",site=1,old=items[0]["값"],new="회송")
            run(act)
            if issue=="candidate":
                (w/"proposal-1.ons").write_bytes(source.read_bytes())
                refused(apply,"E_EDIT_MISMATCH")
            if issue=="stale":
                source.write_bytes((w/"proposal-1.ons").read_bytes())
                refused(apply,"E_REVISION")
            if issue=="retry":
                refused(lambda:run(dict(act,old="틀림")),"E_PATCH")
                refused(apply,"E_TOOL")
            if issue=="closed":
                run(dict(tool="ask",question="둘 중 어느 쪽인가요?"))
                refused(apply,"E_CLOSED")
            assert not (w/"reviewed.ons").exists()
    assert not api.decode('{"tool":"list","tool":"apply"}',api.menu(1,1,True))
    return dict(retried=True,identicalRevision=results[0],wrongChanges=2,correctChanges=1,originalProtected=True,
                modelCalls=0,guards=["candidate","stale","retry","closed"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    path=t.OUT/"precheck.json"
    if "--record" in sys.argv and not path.exists():t.seal(path,result)
    if path.exists():assert t.read(path)==result
    print(result)
