"""Reuse established project, literal receipt, cost, model, and independent oracle paths."""
import quantities_lab as earlier
from quantities_lab import (ROOT,TOOLS,PRIOR,flags,digest,wire,read,call,signature,patch,sys,
    Path,shutil,subprocess,tempfile,driver,lab,prev,last,MODELS,Counter,random,json,re,summary,INPUTS,perf_counter)
from regress_choices import OUT,EXE
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_choices as adapter
BASE=OUT/"trial";LOG=BASE/"trials.jsonl";STAGES=BASE/"stages.jsonl";LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
PREVIOUS=earlier.OUT/"verification.json"
GROUPS=dict(open=16,located=2,ask=4)
ARMS=("units","search","quote-units","select")
IMAGE=OUT/"근거확장.obc";ARBITER=OUT/"후보판정.obc"
def invoke(*args,fail=None):
    s=call(*map(str,args),exe=EXE,fail=fail)
    return s if fail else json.loads(s)
def previous():
    assert digest(PREVIOUS)=="2dc3cc7abfe7b4a668d12cfa0867243f994bbb8d4b0d8abc21a2d6031e5ad489"
    data=read(PREVIOUS)
    for base,k in ((ROOT,"sourceSha256"),(earlier.OUT,"outputSha256")):
        assert all(digest(base/f)==h for f,h in data[k].items())
    assert digest(IMAGE)==digest(earlier.IMAGE) and digest(EXE)==digest(OUT/"omnis.exe")
    return data
def app(c):
    rows=lab.source(c).decode().splitlines()
    if c["shared"]:
        for i,line in enumerate(rows):
            if line.startswith(("1-4 반환 ","2-4 반환 ")):
                key,expr=line.split(" 반환 ")
                rows[i]=key+" 반환 "+c["names"][0]+"::공통(값:"+expr+")"
    return ("\n".join(rows)+"\n").encode()
def expected(c,side,x,y):
    n=c["amount"]
    val=n*(1+x)*(1+y)+n*int(c["shared"])+int(c["shape"]=="tier"and x>0)*7
    if c.get("side")==side:val+=(c["new"]-n)*(1,x,y,x*y)[c["index"]]
    return val
def lib(c,j,values):
    x,y=c["axes"]
    numbers=iter(values);f={}
    for k in c["order"]:
        s=[str(next(numbers))for _ in range(prev.terms(c)[k])]
        f[k]=s[0]if len(s)==1 else f"({s[0]}+{s[1]}-{s[2]})"
    assert next(numbers,None)is None
    code=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수","1-3 출력 정수"]
    if c["shape"]=="factor":
        assert c["order"]==[0,1,3,2]
        code.append(f"1-4 반환 {f[0]}+{x}*({f[1]}+{y}*{f[3]})+{f[2]}*{y}")
    elif c["shape"]=="tier":
        terms=[f[0],x+"*"+f[1],y+"*"+f[2],x+"*"+y+"*"+f[3]]
        code.extend(["1-4 상수 소계 값:"+"+".join(terms[k]for k in c["order"]),
                     f"1-5 조건 값:{x}>0","1-5-1 참일때","1-5-1-1 반환 소계+7","1-5-2 거짓일때","1-5-2-1 반환 소계"])
    else:
        assert c["shape"]=="mirror" and c["order"]==[2,3,0,1]
        code.append(f"1-4 반환 ({f[2]}+{f[3]}*{x})*{y}+({f[0]}+{f[1]}*{x})")
    if j==0 and c["shared"]:
        code.extend(["","2 함수 공통 모듈:규정 범위:공개","2-1 입력 값 종류:정수","2-2 출력 정수",f"2-3 반환 값+{c['amount']}"])
    return last.pin("\n".join(code),c["uid"]+"/"+str(j),1,True).encode()
def prepare(p,c):
    with patch.multiple(prev,app=app,lib=lib,expected=expected),patch.object(last,"EXE",EXE):
        prev.build(p,c)
        # Only statements containing a whole coefficient group have alternatives.
        listing=invoke("literals",*flags(p),"--context",1,128)
        listing["rows"]=[r for r in listing["rows"]if r["length"]>=4]
        with patch.object(last,"invoke",lambda *a:listing):policy=last.policy_for(p,c)
        driver.sealed(p/"alternatives.json",policy)
def app_table(p,labels):
    table=p/"app.units"
    call("project-units",*flags(p),"--template",table,exe=EXE)
    lines=table.read_text("utf8").splitlines()
    for i in range(2,len(lines)):
        row=lines[i];part=row.split()[0].split("-")[-1]
        if row.endswith('"증감"'):value="?"
        elif "input"in row and part in ("1","2"):value=labels[int(part)-1][0]
        else:value="원"
        lines[i]=row.replace(" ? "," "+value+" ")
    table.write_bytes(("\n".join(lines)+"\n").encode())
def register(p,c):
    t=perf_counter()
    app_table(p,c["labels"])
    with patch.object(earlier,"EXE",EXE):cost=earlier.bind(p,c["labels"])
    graph=invoke("project-units",*adapter.project_args(p))
    assert adapter.validate_graph(p,graph,adapter.bindings(p))
    cost.update(nativeCalls=6,ms=round((perf_counter()-t)*1000,3))
    return cost
def build(p,c):
    prepare(p,c)
    c["setup"]=register(p,c)
    c["files"]=signature(p)
    return c
def recheck(p,case,home,receipt,execute):
    with patch.object(earlier,"EXE",EXE):
        changed=earlier.confirm(p,case,home,receipt,execute)
    dest=home/"result";edit,=receipt["plan"]["changes"]
    arg=flags(dest)+["--app",p/"app.units"]
    for pkg in sorted(p.glob("*.ons")):
        data=read(pkg)
        table=home/"result.units"if data["packageId"]==edit["packageId"]else pkg.with_suffix(".units")
        arg+=["--check",table]
    graph=json.loads(execute("project-units",*arg))
    assert graph["lock"]==digest(dest/"omnis.lock")
    assert graph["documents"][0]["revision"]==digest(p/"program.omni")
    result,=[d for d in graph["documents"]if d["package"]==edit["packageId"]]
    assert result["revision"]==changed["revision"]and result["contract"]==changed["contract"]
    site,=[s for s in result["sites"]if s["node"]==edit["statement"]["id"]and s["path"]==edit["literalPath"]]
    assert site["value"]==edit["new"]
    return dict(changed,lock=graph["lock"],powers=site["powers"])
def episode(p,home,c,arm,model,respond):
    old=prev.oracle
    def grader(case,home,receipt,execute):
        r=old(case,home,receipt,execute)
        if receipt:r["rechecked"]=recheck(p,case,home,receipt,execute)
        return r
    with patch.multiple(last,EXE=EXE,IMAGE=IMAGE,policy=adapter),patch.multiple(prev,oracle=grader,app=app,lib=lib,expected=expected):
        return last.episode(p,home,c,arm,model,respond)
def example(shape="tier"):
    return dict(last.dev(),uid="choices-dev/"+shape,func="기준액",roles=["급속요금","완속요금"],axes=["차량수","대기시간"],
                shape=shape,order={"mirror":[2,3,0,1],"factor":[0,1,3,2],"tier":[1,2,3,0]}[shape],
                labels=[["차량","대","car"],["시간","hour"]],equal=1)
