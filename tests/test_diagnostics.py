"""Only old development fixtures may be used while preparing the trial."""
import trial_diagnostics as t
from trial_diagnostics import EXE,ROOT,read,digest,cli,adapter,api
from tempfile import TemporaryDirectory
from pathlib import Path
import json

def check():
    f=t.prev.OUT/"전시요금.ons"
    x=t.prev.OUT/"전시요금.examples"
    r=read(f)["revision"]
    initial=digest(f)
    def change(site=1,old="0",new="500"):
        return dict(site=site,old=old,new=new)
    cases=[
        ([change(),change(2,old="제로")],2,"integer","old"),
        ([change(new="100원")],1,"integer","new"),
        ([change(old="8")],1,"stale","old"),
        ([change(new="0")],1,"unchanged","new"),
        ([change(),change()],2,"duplicate","site")]
    for changes,i,why,field in cases:
        for detail in (False,True):
            with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                host=adapter.DiagnosticReview(EXE,f,r,x,digest(x),tmp,roles=True,enforce=False,explain=detail)
                listing=host.act(dict(tool="list"))["값목록"]
                s=host.engine
                try:res=host.act(dict(tool="edit",changes=changes))
                except api.Reject as e:assert not detail and str(e)=="E_PATCH"
                else:
                    assert detail and res==dict(error="E_PATCH",항목=i,site=changes[i-1]["site"],
                        필드=field,이유=why,안내=adapter.HINTS[why][1])
                    assert r not in str(res)
                assert len(listing)>2 and not list(Path(tmp).iterdir()) and not host.pending
                assert host.edits==1 and s.calls.count("diagnose-value")==1
                if detail and why=="integer":
                    try:s.plan_many(changes)
                    except adapter.Refusal as e:
                        assert adapter.explain_item(s,changes,e.doc)
                        for k in ("id","revision","path","packageId","at","item","kind","reason","field","operation"):
                            assert not adapter.explain_item(s,changes,{**e.doc,k:None})
                    else:raise AssertionError()
                assert host.act(dict(tool="edit",changes=[change()]))["바뀐기능수"]==1
                host.act(dict(tool="apply"))
                assert cli("run",Path(tmp)/"reviewed.ons")=="[0, 500]" and digest(f)==initial
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        h=adapter.DiagnosticReview(EXE,f,r,x,digest(x),tmp,explain=True)
        h.act(dict(tool="list"))
        h.act(dict(tool="edit",changes=[change()]))
        assert h.pending
        assert h.act(dict(tool="edit",changes=[change(new="a")]))["이유"]=="integer"
        assert h.pending is None and not (Path(tmp)/"reviewed.ons").exists()
    return dict(modelCalls=0,recoveries=2*len(cases),invalidEnvelope=20,stalePreviewCleared=True)

if __name__=="__main__":print(check())
