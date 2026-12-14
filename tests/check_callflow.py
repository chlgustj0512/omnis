from callflow_fixture import *
from copy import deepcopy

def run(steps,slot=0,old=0,new=0):
    return json.loads(call("run",IMAGE,"호출::전개","--arg",client.wire(steps),
                      "--arg",str(slot),"--arg",str(old),"--arg",str(new),exe=EXE))

def graphs():
    invalid=[
        ([],),([[1,0]],),([[1,1,1]],),([[0,0,9]],),([[2,1,1]],),([[1,0,0],[3,0,1]],),
        ([[1,0,0],[7,1,1]],),([[1,0,0],[4,1,1],[4,2,1]],),([[1,0,0],[4,1,1],[4,2,2]],),
        ([[0,1,2]],1,3,9),([[0,1,2],[0,1,3]],1,2,9),([[0,1,2]],2,2,9),
        ([[1,0,0]]*257,),([[0,1,10**150]],),([[0,1,10**81],[4,1,1]],)]
    for v in invalid:assert run(*v)==[],v
    rng=random.Random(23614)
    xs=[-10**18,-11,0,1,17,10**36+1]
    for i in range(64):
        a,b,d,e=[rng.randint(-10**31,10**31)for _ in range(4)]
        z=rng.randint(-10**31,10**31)
        # Two invocations of the same constant owner. Mutate both uses.
        steps=[[1,0,0],[0,1,a],[0,2,b],[4,1,2],[2,4,3],[0,1,a],[0,3,d],
               [4,6,1],[3,8,7],[4,5,9],[0,4,e],[2,10,11]]
        p,q,r=run(steps,1,a,z)
        for x in xs:assert p+q*x+r*x*x==(z*x+b)*(z*x-d)+e
    return dict(invalid=len(invalid),generated=64,comparisons=len(xs)*64)

def controls(w):
    result=graphs()
    call("build",SOURCE,w/"again.obc",exe=EXE)
    assert digest(w/"again.obc")==digest(IMAGE)
    p=make_demo(w/"basic")
    files=before.files(p)
    assert before.ui.run(p,Q)["status"]!="review"
    review=client.run(p,Q)
    assert review["calculation"]["after"]==dict(fixed=9,rate=14,square=0)
    assert review["change"]["function"]=="도우미"
    def stop(q,reason):
        r=client.run(p,q,review["copyKey"],w/"unsafe")
        assert not r["saved"]and r["reason"]==reason and not (w/"unsafe").exists(),r
    stop(Q+" ","E_PRIOR")
    stop(Q.replace("정규반","체험반"),"E_PROTECTED")
    stop(Q.replace("14원","14점"),"E_UNIT_LABEL")
    stop(Q.replace("수강단가","비용"),"E_KIND")
    for f in (p/"terms.json",p/"omnis.lock",p/"program.omni",p/"unit1.units",p/"unit2.ons"):
        raw=f.read_bytes()
        f.write_bytes(raw+b"\n")
        try:
            assert not client.run(p,Q,review["copyKey"],w/"unsafe")["saved"]
            assert not (w/"unsafe").exists()
        finally:f.write_bytes(raw)
    dest=w/"copy"
    saved=client.run(p,Q,review["copyKey"],dest)
    assert saved["saved"]and saved["checkedProbes"]==12 and files==before.files(p)
    assert client.run(p,Q,review["copyKey"],dest)["reason"]=="E_DESTINATION"
    assert client.run(dest,Q.replace("9원을 14","14원을 15"))["status"]=="review"
    assert call("run",dest/"program.obc","앱::비교","--arg","8",exe=EXE)=="[121, 81]"
    shared=make_demo(w/"shared",extra=SHARED)
    refuse=client.run(shared,Q)
    assert refuse["reason"]=="E_SHARED_CALL"and refuse["alsoUsedBy"]==["남은반"]and not refuse["saved"]
    fixed=Q.replace("수강단가","등록비")
    assert client.run(shared,fixed)["change"]["function"]=="참가비"
    assert client.run(make_demo(w/"twice",body="도우미(수:수)+도우미(수:수)+9"),Q)["reason"]=="E_EFFECT"
    assert client.run(make_demo(w/"amb",body="도우미(수:수)+9+9"),fixed)["reason"]=="E_MULTIPLE"
    assert client.run(make_demo(w/"cubic",helper="수*수*수*9"),fixed)["reason"]=="E_POLYNOMIAL"
    curve=make_demo(w/"curve",helper="수*수*9")
    assert client.run(curve,Q)["reason"]=="E_EFFECT"
    assert client.run(curve,fixed)["calculation"]["after"]==dict(fixed=14,rate=0,square=9)
    arg=make_demo(w/"args",helper="수*1",body="도우미(수:수+9)",plain=True)
    actor=client.ui.Plain(*client.ui.project(arg)[:3])
    a=client.ui.review(actor,fixed.replace("등록비","기본료"))["result"]
    assert a["change"]["literalPath"]=="$.A1.R",a
    client.ui.publish(actor,a["copyKey"],w/"arged")
    orig=client.ui.read(arg/"unit1.ons")
    changed=client.ui.read(w/"arged"/(orig["packageId"]+".ons"))
    next(n for n in changed["nodes"]if n["kind"]=="function")["attributes"]["name"]="곁가지"
    try:client.only_change(orig,changed,a["change"])
    except client.editor.Unsupported as e:assert str(e)=="E_SCOPE"
    else:raise AssertionError("collateral change allowed")
    # Verify both the scope trap and the acceptance of multiple legal changes
    # using the same byte-for-byte oracle as in the paired run.
    case=dict(uid="development",shape="dual",state="bound",variant=1,roles=["아침수업료","저녁수업료"],
        names=["새벽빛","저녁빛"],func="수업비",values=[[7,15,15],[7,15,15]],quantity="명",amount="원",
        terms={"등록비":dict(kind="기본료",unit="원")},protect=[],group="open",side=0,allow=[1,2],new=17)
    dual=w/"dual";build(dual,case)
    case.update(files=before.files(dual),request="아침 등록비 15원을 17원으로 바꿔 줘. 둘 중 하나 아무 곳이나.")
    trial=w/"trial";trial.mkdir()
    verdict=episode(dual,trial,case,"flow","none",None)["check"]
    assert verdict["complete"]
    trap=w/"trap";trap.mkdir()
    wrong=episode(dual,trap,dict(case,side=1),"flow","none",None)["check"]
    assert wrong["totalOK"]and not wrong["complete"]and not wrong["scopeOK"]
    for i in (1,2):
        # Repack each legal answer separately through the native writer.
        def pick(actor,r):
            form=actor.forms[r.role]
            site=next(s for s in form.sites if actor.refs[s.target]["function"]==("단계합"if i==1 else "수업비")and s.value==15)
            return site.action(17),client.expand(actor,form.steps,site.index,15,17)
        alt=w/f"alt{i}";alt.mkdir()
        with patch.object(client.editor,"choose",pick):
            assert episode(dual,alt,case,"flow","none",None)["check"]["diff"]==[0,i,15,17]
    cfg,oldcases=before.inspect_suite()
    old=w/"old";old.mkdir()
    x=episode(before.BASE/"8",old,oldcases[8],"flow","none",None)
    assert x["check"]["complete"]and x["shape"]=="square"
    return dict(**result,shared=refuse["alsoUsedBy"],stale=5,equivalentEdits=2,trapRejected=True,regression=8)

if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:print(controls(Path(tmp)))
