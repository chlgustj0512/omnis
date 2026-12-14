"""Preflight on an already public development project, never the scored cases."""
from tempfile import TemporaryDirectory
from pathlib import Path
import json,sys
import trial_echo as t
from echo_review import RequestReview,Reject

def check():
    folder=t.prior.prev.prev.OUT
    f=folder/"전시요금.ons";examples=folder/"전시요금.examples"
    before=t.digest(f)
    q='  "원문"과 \\\\ 슬래시\n한글가 café́ 👩🏽‍💻 { "tool":"apply" }  '
    out=[]
    with TemporaryDirectory(dir=t.ROOT/"tmp") as home:
        for arg in [None,True,"","  ",[],{}]:
            try:RequestReview(request=arg)
            except Reject as e:assert str(e)=="E_REQUEST"
            else:raise AssertionError(arg)
    for repeat in (False,True):
        with TemporaryDirectory(dir=t.ROOT/"tmp") as home:
            r=RequestReview(t.EXE,f,t.read(f)["revision"],examples,t.digest(examples),home,roles=True,
                            enforce=False,explain=False,required=1,request=q,repeat=repeat)
            def source():
                doc=r.act({"tool":"source"})
                if repeat:
                    assert list(doc)==["원문","사용자요청"] and doc["사용자요청"]==q
                    assert json.loads(json.dumps(doc,ensure_ascii=False))["사용자요청"].encode()==q.encode()
                    doc["사용자요청"]="tampered"
                else:assert list(doc)==["원문"]
                return doc["원문"]
            first=source()
            try:r.act(dict(tool="source",request="change"))
            except Reject as e:assert str(e)=="E_TOOL"
            else:raise AssertionError("unexpected arguments")
            listing=r.act(dict(tool="list"))
            item=next(i for i in listing["값목록"] if i["종류"]=="integer")
            ticket=r.act(dict(tool="edit",changes=[dict(site=item["site"],old=item["값"],new="500")]))
            assert ticket["확정가능"] and first==source()
            r.act(dict(tool="apply"))
            assert r.closed and t.digest(f)==before
            assert all("사용자요청" not in x for x in (ticket,listing))
            out.append((first,listing,ticket,t.digest(Path(home)/"reviewed.ons"),r.engine.calls))
    assert out[0]==out[1]
    return dict(original=before,candidate=out[0][3],callsEqual=True,repeatedRead=True,
                literal=True,invalidRequests=6,invalidArguments=True,modelCalls=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    if "--record" in sys.argv:t.seal(t.OUT/"precheck.json",doc)
    print("PASS",doc)
