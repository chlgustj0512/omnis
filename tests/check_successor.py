"""Native and high-level controls. All negative cases must leave no edited project."""
from successor_lab import *
from check_units import fill
def power(w):
    p=w/"power";p.mkdir()
    src=p/"source.omni"
    src.write_bytes(prev.last.pin("1 함수 넓이 모듈:측정 범위:공개\n1-1 입력 길이 종류:정수\n1-2 출력 정수\n1-3 반환 길이^2","power/test",1,True).encode())
    pkg=p/"unit.ons"
    call("pack",pkg,src,exe=EXE)
    call("lock",p/"omnis.lock",pkg,"측정","도형",exe=EXE)
    (p/"program.omni").write_bytes("1 함수 계산 모듈:앱 범위:공개\n1-1 입력 변 종류:정수\n1-2 출력 정수\n1-3 반환 도형::넓이(길이:변)\n".encode())
    call("units",pkg,"--template",p/"unit.units",exe=EXE)
    f=p/"app.units"
    call("project-units",*flags(p),"--template",f,exe=EXE)
    f.write_bytes(fill(f.read_text("utf8"),{'"변"':"m"}).encode())
    invoke("project-units",*api.project_args(p))
    before=signature(p)
    a=raw(p,[(1,1,2,3)])
    invoke("preview-linked",*a,fail="E_UNIT_DRIFT")
    assert before==signature(p)
    return "E_UNIT_DRIFT"

def native(w):
    p=w/"src";shutil.copytree(prev.BASE/"3",p)
    before=signature(p)
    catalog=invoke("literals",*flags(p),"--context",1,128)
    a=raw(p,[(1,1,335,-32),(1,6,335,1001)])
    # Fixed and second-axis terms are the first and last literal in this fixture.
    a+=["--probe","앱::긴급요금","--arg",0,"--arg",0,"--want",-32]
    r=invoke("preview-linked",*a)
    assert r["behavior"]=="probes" and len(r["plan"]["changes"])==2
    dest=w/"batch"
    save=["--expect",r["ticket"],"--out",dest]
    reject=[]
    def fails(code,args=a,extra=save):
        invoke("save-linked",*args,*extra,fail=code)
        assert not dest.exists()
        reject.append(code)
    changed=p/"unit1.units";data=changed.read_bytes()
    changed.write_bytes(data+b"# changed note\n")
    fails("E_EXPECT")
    changed.write_bytes(data.replace(read(p/"unit1.ons")["revision"].encode(),b"0"*64))
    fails("E_UNIT_STALE")
    changed.write_bytes(data)
    dup=a.copy();dup[dup.index(changed)]=p/"unit0.units"
    fails("E_UNIT_DUPLICATE",dup)
    wrong=a[:-1]+[1200]
    ticket=invoke("preview-linked",*wrong)
    assert not ticket["checksPassed"]
    fails("E_PROBE",wrong,["--expect",ticket["ticket"],"--out",dest])
    assert r["checksPassed"],r["plan"]["probes"]
    assert invoke("save-linked",*a,*save)==r
    after=signature(dest)
    invoke("save-linked",*a,*save,fail="E_IO")
    assert after==signature(dest) and before==signature(p)
    invoke("project-units",*api.project_args(dest))
    new=invoke("literals",*flags(dest),"--context",1,128)
    row,=[v for v in new["rows"] if v["statement"]["id"]==catalog["rows"][0]["statement"]["id"]]
    assert row["values"]==["-32","335","335","335","335","1001"]
    return dict(rejected=reject+["E_IO"],values=row["values"],checked=r["checkedSites"])

def copies(w):
    p=w/"dev";c=example(p)
    sessions=[]
    files=signature(p)
    r=runedit(p,DEV[0]);key=r["key"]
    where=r["review"]["plan"]["changes"][0]
    assert where["literalPath"]==read(p/"alternatives.json")["groups"][0]["order"][0]
    rejected=[]
    def reject(code,src=p,q=DEV[0],action=invoke,dest=w/"refused"):
        try:runedit(src,q,dest,key,action)
        except ValueError as exc:assert code==str(exc),exc
        else:raise AssertionError(code)
        assert not dest.exists() and not list(w.glob(".omnis-*"))
        rejected.append(code)
    reject("E_EXPECT",q=DEV[0].replace("올려","바꿔"))
    reject("E_DEST",dest=p/"inside")
    a=p/"alternatives.json";old=a.read_bytes()
    reg=p/"quantities.json";data=reg.read_bytes()
    policy=read(a);policy["groups"][1]["order"].reverse()
    a.write_bytes(wire(policy).encode())
    reject("E_REGISTRATION")
    reg.write_bytes(wire(dict(read(reg),files=api.bindings(p))).encode())
    reject("E_EXPECT")
    policy["groups"][1]["order"][0]="$.invented"
    a.write_bytes(wire(policy).encode())
    reg.write_bytes(wire(dict(read(reg),files=api.bindings(p))).encode())
    reject("E_POLICY_PATH")
    a.write_bytes(old);reg.write_bytes(data)
    def interrupt(*args):
        result=invoke(*args)
        if args[0]=="save-linked":
            (Path(args[args.index("--out")+1])/"program.obc").write_bytes(b"invalid")
        return result
    reject("E_ARTIFACT",action=interrupt)
    for bad in ("등반은 구간당 말고 시간당 27m에서 34m로 고쳐 줘.",
                "등반은 per section 시간당 제외 27m에서 34m로 바꿔 줘.",
                "등반은 시간당 27s에서 34s로 바꿔 줘.",
                "등반은 시간당 27m에서 34m로 낮춰 줘.",
                "등반 하산은 구간마다 27m에서 34m로 바꿔 줘.",
                "단풍::공통에서 한 번만 27m에서 34m로 바꿔 줘."):
        res=runedit(p,bad)
        assert res["status"] in ("ask","held"),bad
        rejected.append(res["reason"])
    previous=p
    for i,q in enumerate(DEV):
        dest=w/str(i);unchanged=signature(previous)
        answer=runedit(previous,q)
        if i==1:reject("E_EXPECT",previous,q)
        saved=runedit(previous,q,dest,answer["key"])
        assert saved["status"]=="saved" and signature(previous)==unchanged
        sessions.append(saved["session"])
        assert read(dest/"alternatives.json")["groups"]==read(p/"alternatives.json")["groups"]
        if i==1:
            edit,=saved["review"]["plan"]["changes"]
            for k in ("literalPath","functionId","packageId"):
                assert edit[k]==where[k]
        previous=dest
    assert len(set(sessions))==3 and signature(p)==files
    q=read(prev.SUITE)["requests"][10]["request"]
    sample=prev.BASE/"10"
    assert runedit(sample,q,reader="search")["reason"]=="conflict"
    new=runedit(sample,q)
    assert new["status"]=="review" and new["intent"]["partial"]=="시간당" and new["intent"]["rule"]==4
    return dict(sessions=sessions,files=files,rejected=rejected,partial=new["intent"]["partial"])
def tests():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        return dict(binary=digest(EXE),drift=power(w),batch=native(w),chain=copies(w))
if __name__=="__main__":
    assert __debug__
    result=tests()
    if "--record" in sys.argv:driver.sealed(OUT/"checks.json",result)
    assert result==read(OUT/"checks.json")
    print("PASS",result["batch"],result["chain"]["rejected"])
