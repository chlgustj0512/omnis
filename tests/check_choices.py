"""Adversarial controls, linked type inference, and prior binary parity."""
from choices_lab import *
import check_quantities as past
import check_equivalence as eq
import hashlib
DEV=["급속 요금은 차량 한 개당 27원에서 33원으로 올려 줘.",
     "완속은 한 번만 받는 기본요금을 27원에서 33원으로 올려 줘.",
     "급속은 차량당 시간마다 27원에서 33원으로 올려 줘."]
def native(w):
    p=w/"active";c=build(p,example())
    a=adapter.project_args(p)
    data=invoke("project-units",*a)
    rev=invoke("project-units",*a[:3],*a[5:7],*a[3:5],*a[7:9],*a[-2:],*a[9:11])
    assert data==rev and adapter.validate_graph(p,data,adapter.bindings(p))
    assert data["documents"][0]["inferred"]==4
    for pkg in p.glob("*.ons"):
        assert invoke("units",pkg,"--check",pkg.with_suffix(".units"))in data["documents"]
    failures=[]
    def reject(args,name):
        invoke("project-units",*args,fail=name);failures.append(name)
    reject(a[:-2],"E_ARGUMENT")
    reject([*a[:-1],a[-3]],"E_UNIT_DUPLICATE")
    f=p/"app.units";s=f.read_bytes()
    f.write_bytes(s.replace(" - 차량 ".encode()," - 시간 ".encode(),1))
    reject(a,"E_UNIT_MISMATCH")
    f.write_bytes(s.split(b"\n",1)[0]+b"\n")
    reject(a,"E_UNIT_MISSING")
    f.write_bytes(s)
    src=p/"program.omni";raw=src.read_bytes();src.write_bytes(raw+b"\n")
    reject(a,"E_UNIT_STALE")
    # Remake the app's local identity after swapping two same-typed
    # argument values. The module alone remains well-typed.
    swapped=raw.replace("대기시간:대기시간,차량수:차량수".encode(),"대기시간:차량수,차량수:대기시간".encode(),1)
    assert swapped!=raw
    src.write_bytes(swapped)
    call("build",src,w/"crossed.obc",*a[1:7],exe=EXE)
    f.write_bytes(s.replace(hashlib.sha256(raw).hexdigest().encode(),digest(src).encode(),1))
    reject(a,"E_UNIT_MISMATCH")
    src.write_bytes(raw);f.write_bytes(s)
    assert signature(p)==c["files"]
    rejected=[]
    for args,out in [([1,1,0,0,[1]], [1]),([0,0,3,3,[2,3]],[3]),([2,1,0,0,[1,2]],[]),
            ([0,0,0,2,[2]],[]),([2,0,0,2,[2]],[]),([0,0,3,2,[2,3]],[]),
            ([1,1,0,0,[1,1]],[]),([4,0,4,4,[1,2,3]],[]),([0,3,0,0,[3]],[]),([0,0,8,8,[1,2]],[])]:
        assert invoke("run",ARBITER,"후보::승인",*[v for i in args for v in ("--arg",wire(i))])==out
        if not out:rejected.append(args)
    def check(q,ans=None,run=invoke):
        return adapter.inspect(p,q,IMAGE,run,[],"select"if ans else "search",lambda *args:ans)
    for ans in ('{"choice":"첫째","choice":"첫째","evidence":"차량 한 개당"}',
            wire(dict(choice="둘째",evidence="차량 한 개당")),wire(dict(choice="첫째",evidence="차량")),
            wire(dict(choice="첫째",evidence="차량 한 개당",id="x")),wire(dict(choice="곱",evidence=DEV[0]))):
        assert check(DEV[0],ans)["status"]!="review"
    assert check(DEV[0],wire(dict(choice="첫째",evidence="차량 한 개당")))["status"]=="review"
    for text in ("차량당 말고 시간당","차량당 한 달마다","시간당 그리고 차량당","차량당 기본요금을","기본액 말고 차량당","차량당 취소"):
        assert check(DEV[0].replace("차량 한 개당",text))["status"]!="review"
    assert check(DEV[1])["intent"]["rule"]==1
    assert check(DEV[2])["intent"]["rule"]==4
    def change(*parts):
        result=invoke(*parts)
        if parts[0]=="preview-goals":f.write_bytes(s+b"# late\n")
        return result
    assert check(DEV[1],run=change)["reason"]=="stale-registration"
    f.write_bytes(s)
    assert check(DEV[0].replace("급속 요금","급속 완속"))["reason"]=="ask-target"
    assert check(DEV[1].replace("완속은","단풍::공통에서"))["reason"]=="shared-or-unknown"
    # A locally valid synonym can conflict with the independent axis name.
    dictionary=p/"unit0.words";words=dictionary.read_bytes()
    dictionary.write_bytes(words.decode().replace("차량 대 car","차량 대 car 대기시간").replace("시간 hour","시 hour").encode())
    # Registering a conflicting unit is caught in native quantities.
    invoke("quantities",p/"unit0.ons","--check",p/"unit0.units","--words",dictionary,"--basis","대기시간당",fail="E_QUANTITY_WORDS")
    dictionary.write_bytes(words.decode().replace("차량 대 car","차량 대 car 대기시간").encode())
    reg=p/"quantities.json";old=reg.read_bytes()
    reg.write_bytes(wire(dict(read(reg),files=adapter.bindings(p))).encode())
    assert check(DEV[0].replace("차량 한 개당","대기시간당"))["reason"]=="conflict"
    reg.write_bytes(old);dictionary.write_bytes(words)
    assert signature(p)==c["files"]
    return dict(source=digest(p/"program.omni"),faults=failures,veto=rejected,files=c["files"])
def test(w):
    call("build",TOOLS/"후보판정.omni",w/"rule.obc",exe=EXE)
    assert digest(w/"rule.obc")==digest(ARBITER)
    testcases=native(w);saved=[]
    for shape in ("factor","mirror","tier"):
        p=w/shape;c=build(p,example(shape))
        def mock(*args):
            return dict(answer=wire(dict(choice="첫째",evidence="차량 한 개당")),input=5,output=4,requestHash="dev")
        for arm in ("select","search"):
            with tempfile.TemporaryDirectory(dir=w)as d:
                sample=dict(c,request=DEV[0],new=33,index=1,side=0,group="open",question=None)
                r=episode(p,Path(d),sample,arm,"dev",mock)
                assert r["check"]["complete"]and r["analysis"]["proof"] and len(r["turns"])==int(arm=="select")
                saved.append(r["check"])
        # The two implementations are semantically and structurally identical.
        assert saved[-1]==saved[-2]
    return dict(binary=digest(EXE),arbiter=digest(ARBITER),controls=testcases,receipts=saved)
def legacy(w):
    with patch.multiple(earlier,EXE=EXE,IMAGE=IMAGE),patch.multiple(past,EXE=EXE,IMAGE=IMAGE):
        r=past.test(w)
        r["equivalence"]=past.old(w)
    assert r==dict(read(earlier.OUT/"checks.json"),binary=digest(EXE))
    return digest(earlier.OUT/"checks.json")
if __name__=="__main__":
    assert __debug__
    previous()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        result=test(Path(d))
        print("PASS 3 shapes and linked controls",flush=True)
        result["priorChecks"]=legacy(Path(d))
    if "--record"in sys.argv:driver.sealed(OUT/"checks.json",result)
    assert result==read(OUT/"checks.json")
    print("PASS quantity and equivalence parity")
