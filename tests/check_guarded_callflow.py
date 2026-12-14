"""Safety checks after the sealed trial. Never merge these into first-use scores."""
from run_callflow import *
import shutil
from copy import deepcopy
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT/"release"),*sys.path]):
    import omnis_checked_flow as guarded
SOURCE_GUARD=ROOT/"src/tools/omnis_checked_flow.py"
assert guarded.ui.HERE==OUT/"release" and guarded.ui is not client.ui

def inspect(w):
    assert digest(SOURCE_GUARD)==digest(OUT/"release"/SOURCE_GUARD.name)
    for f in (OUT/"release").iterdir():
        if f.name!=SOURCE_GUARD.name:assert digest(OUT/f.name)==digest(f)
    cfg,cases=inspect_suite()
    audit=get("audit")
    raw=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    preserved=0
    refusals=[]
    # Re-run the recorded answers in the same order, matching the prompt
    # payload byte for byte. No new model trial and no score substitution.
    for idx,r in enumerate(raw):
        if r["arm"]!="flow":continue
        c=cases[r["index"]]
        home=w/str(idx);home.mkdir()
        def respond(messages,schema,j):
            reply=r["turns"][j]["reply"]
            assert sha256(prev.payload(r["model"],schema,messages)).hexdigest()==reply["requestHash"]
            return reply
        with patch.object(scenario,"client",guarded.flow),patch.object(scenario,"grade",by_identity):
            check=episode(BASE/str(r["index"]),home,c,"flow",r["model"],respond)
        assert check["turns"]==r["turns"]
        if r["check"]["saved"]and not r["check"]["complete"]:
            assert check["status"]=="ask"and check["result"]["reason"]=="E_FREQUENCY"
            assert not (home/"result").exists()and "save-literals"not in [op["command"]for op in check["commands"]]
            refusals.append(dict(row=idx,index=r["index"],session=r["model"],reason=check["result"]["reason"]))
        else:
            assert check["status"]==r["status"]and check["check"]==r["check"]
            preserved+=int(r["check"]["complete"])
    assert len(refusals)==1 and preserved==25
    p=make_demo(w/"check")
    q=Q.replace("수강단가","등록비")
    for cue in ("하루 더 할 때마다","한 명씩 늘어날 때마다","한 상자마다","한 시간 추가할 때마다","매일"):
        text=q.replace("등록비",cue+" 붙는 등록비")
        a=guarded.run(p,text)
        assert a["reason"]=="E_FREQUENCY"and not a["saved"],a
    assert guarded.run(p,q.replace("등록비","딱 한 번만 받는 등록비"))["status"]=="review"
    assert guarded.run(p,Q.replace("수강단가","한 명 늘어날 때마다 받는 수강단가"))["status"]=="review"
    assert guarded.run(p,Q.replace("수강단가","딱 한 번만 받는 수강단가"))["reason"]=="E_QUANTITY"
    assert guarded.quantity_evidence("주문마다")==(False,False)
    # First interrupted row stopped on the oracle's initial owner assertion.
    # Recover operation counts separately, not elapsed time.
    aborted=raw[2]
    assert aborted["index"]==11 and aborted["arm"]=="flow"and aborted["route"]=="rules"
    actor=client.ui.Project(*client.ui.project(BASE/"11"))
    with patch.object(client.editor,"read_request",client.app.original):
        result=client.ui.review(actor,cases[11]["request"])
    receipt=client.ui.publish(actor,result["result"]["copyKey"],w/"before-grading")
    assert receipt["change"]["statement"]["path"]=="3-3"and authored(cases[11],receipt["change"])=="2-3"
    assert result["actions"]+["copy"]==aborted["actions"]
    assert [v["command"]for v in actor.log]==[v["command"]for v in aborted["commands"]][:len(actor.log)]
    return dict(rows=34,preserved=preserved,refusals=refusals,source=digest(SOURCE_GUARD),
                interruptedReplay=dict(nativeCalls=len(actor.log),toolCalls=len(aborted["actions"]),tokens=0,ms=None))
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:result=inspect(Path(w))
    if "--record"in sys.argv:save("guard",result)
    assert result==get("guard")
    print("PASS",result)
