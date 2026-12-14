"""Development fixture only. Never pass grading data to PublicReview."""
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import trial_public as t
from trial_public import OUT,EXE,api,digest,read,v,ROOT

def reject(f,code):
    try:f()
    except v.Reject as e:
        assert str(e)==code,(e,code)
        return
    raise AssertionError(code)

def check():
    q=OUT/"좌석안내.ons"
    f=OUT/"좌석안내.examples"
    rev=read(q)["revision"]
    def edit(*indices):
        return dict(tool="edit",changes=[dict(site=i,old="" if i==6 else "예약 가능",new="현장 접수") for i in indices])
    apply=dict(tool="apply")
    for count,force,sites,expected in [(1,True,(6,),False),(1,False,(6,),True),(1,True,(9,),True),
            (1,True,(3,),True),(2,True,(3,9),True),(None,True,(6,),True),(2,True,(3,),False)]:
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            s=api.PublicReview(EXE,q,rev,f,digest(f),tmp,required=count,enforce=force)
            reject(lambda:s.act(edit(3)),"E_TOOL")
            data=s.act(dict(tool="list"))
            assert data==s.act(dict(tool="list")) and s.engine.calls.count("run-examples")==1
            assert len(data["입력예시"])==6 and len(data["값목록"])==9
            assert api.parse(json.dumps(edit(*sites)),s.schema())==edit(*sites)
            view=s.act(edit(*sites))
            assert view["확정가능"]==expected and view["바뀐예시수"]==2*view["바뀐기능수"]
            if not expected:
                reject(lambda:s.act(apply),"E_TOOL")
                assert not (Path(tmp)/"reviewed.ons").exists()
                assert s.act(edit(*([3,9] if count==2 else [9])))["확정가능"]
            receipt=s.act(apply)
            assert read(Path(tmp)/"reviewed.ons")["revision"]==receipt["revision"]
            reject(lambda:s.act(apply),"E_CLOSED")
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        g=Path(tmp)/"example"
        g.write_bytes(f.read_bytes())
        def start():return api.PublicReview(EXE,q,rev,g,digest(f),tmp)
        for mode in ["candidate","invalid","examples"]:
            s=start()
            s.act(dict(tool="list"))
            s.act(edit(9))
            if mode=="candidate":
                s.pending[0].write_bytes(q.read_bytes())
                reject(lambda:s.act(apply),"E_EDIT_MISMATCH")
            elif mode=="invalid":
                reject(lambda:s.act(edit(0)),"E_TOOL")
                reject(lambda:s.act(apply),"E_TOOL")
            else:
                g.write_bytes(g.read_bytes()+b" ")
                reject(lambda:s.act(apply),"E_EXAMPLES")
                reject(start,"E_EXAMPLES")
            (Path(tmp)/"proposal-1.ons").unlink()
        assert not (Path(tmp)/"reviewed.ons").exists()
    for raw in ['{"tool":"list","tool":"list"}','{"tool":"edit","changes":[]}',
                '{"tool":"edit","changes":[{"site":true,"new":"x","old":""}]}','{"tool":"list","answer":0}']:
        assert api.parse(raw,api.menu(4,0,False))=={}
    assert [t.requested(x) for x in ["고쳐 줘","한 곳만","두 곳 모두","한 곳만 또는 두 곳 모두"]]==[None,1,2,None]
    return dict(policyCases=7,staleOrInvalid=3,schema=4,modelCalls=0)

if __name__=="__main__":print(check())
