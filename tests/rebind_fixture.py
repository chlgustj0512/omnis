"""Project builder and independent source-level oracles. No request parser here."""
from trial_segments import ROOT,prev,last,read,files,paths,program,digest,wire,deepcopy,json,Path,tempfile,perf_counter
from check_units import template,fill,call
from source_fixture import pin
import segment_fixture as old
from check_measured import encode

OUT=ROOT/"output/rebind-0.23"
EXE=OUT/"omnis.exe"
BEFORE=ROOT/"output/segments-0.23/omnis.exe"

def layout(c,v):
    shape=c["shape"]
    if shape=="bands":return old.layout(c,v)
    # Unlike a tree of nested conditions, this is a local accumulator, with
    # an optional second increment. An edit must follow the definition site.
    rows=[f"1 함수 {c['func']} 모듈:규정 범위:공개","1-1 입력 수 종류:정수","1-2 출력 정수"]
    if shape=="ledger":
        rows.extend([f"1-3 변수 소계 종류:정수 값:수*{v[0]}",f"1-4 바꾸기 대상:소계 값:소계+{v[1]}",
                     f"1-5 바꾸기 대상:소계 값:소계-{v[2]}","1-6 반환 소계"])
    elif shape=="two":
        rows.extend([f"1-3 상수 배수 종류:정수 값:{v[0]}",f"1-4 변수 합 종류:정수 값:배수*수+{v[1]}",
                     f"1-5 바꾸기 대상:합 값:합+{v[2]}","1-6 return 합"])
    elif shape=="square":
        rows.extend([f"1-3 반환 수*수*{v[0]}+{v[1]}-{v[2]}"])
        return "\n".join(rows),{"1-3":[(i,0)for i in range(3)]}
    else:raise ValueError(shape)
    return "\n".join(rows),{f"1-{3+i}":[(i,0)]for i in range(3)}
def library(c,i,v):
    return pin(layout(c,v)[0],c["uid"]+"/"+str(i),1,True).encode()
def expected(c,values,x):
    if c["shape"]=="bands":return old.expected(c,values,x)
    return [a*(x*x if c["shape"]=="square"else x)+b+(d if c["shape"]=="two"else -d)for a,b,d in values]
def points(c,extra=()):
    if c["shape"]=="bands":return old.points(dict(c,allow=c.get("allow",[])),extra)
    return [-10,0,1,2,5,11,107,10**25+7]
def task(c,v,x):
    if x<0:return '성공(실패(실행실패("음수 요청")))'
    return f'성공(성공({sum(expected(c,v,x))}))'
def build(p,c):
    p.mkdir()
    src,lock,*libs=paths(p)
    args=[]
    for i,pkg in enumerate(libs):
        f=pkg.with_suffix(".omni")
        f.write_bytes(library(c,i,c["values"][i]))
        call("pack",pkg,f,exe=BEFORE)
        args.extend([pkg,"규정",c["names"][i]])
    call("lock",lock,*args,exe=BEFORE)
    src.write_bytes(program(c))
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        image=Path(d)/"original.obc"
        call("build",src,image,"--lock",lock,"--library",libs[0],"--library",libs[1])
        for x in points(c):
            assert json.loads(call("run",image,"앱::비교","--arg",str(x)))==expected(c,c["values"],x)
        for x in (-1,1):assert call("run",image,"앱::완료","--arg",str(x))==task(c,c["values"],x)
    if c["state"]=="plain":return
    policy=dict(format="omnis-terms/1",program=digest(src),lock=digest(lock),packages={},terms=c["terms"])
    for i,pkg in enumerate(libs):
        key=read(pkg)
        dst=pkg.with_suffix(".units")
        raw=fill(template(pkg,dst),{" input ":c["quantity"]," output":c["amount"]})
        dst.write_bytes(raw.encode())
        call("units",pkg,"--check",dst)
        policy["packages"][key["packageId"]]=dict(revision=key["revision"],table=digest(dst),protected=i in c["protect"])
    (p/"terms.json").write_bytes(encode(policy))
    if c["state"]=="stale":
        # A changed source with an old attachment is valid code but not eligible for a copy.
        src.write_bytes(src.read_bytes()+b"\n")
    elif c["state"]=="missing":libs[1].with_suffix(".units").rename(p/"withheld.data")
    else:assert c["state"]=="bound"

def grade(actor,c,receipt,home,run):
    """Read actual files. Regenerate both reference packages without editor code.
    Compare every public route, aggregate total and asynchronous success/failure."""
    dest=home/"result"
    if not dest.exists():
        assert receipt is None
        return dict(saved=False,complete=False)
    assert receipt["saved"] and c["state"]in ("plain","bound")
    change=receipt["change"]
    side=c["names"].index(change["alias"])
    assert side not in c["protect"]and change["function"]==c["func"]
    address=layout(c,c["values"][side])[1]
    index,offset=address[change["statement"]["path"]][change["position"]-1]
    oldvalue=c["values"][side][index];new=int(change["new"])-offset
    assert oldvalue+offset==int(change["old"])and oldvalue!=new
    actual=deepcopy(c["values"]);actual[side][index]=new
    flags=["--lock",dest/"omnis.lock"];lock_args=[]
    for i in range(2):
        src=home/f"reference{i}.omni";src.write_bytes(library(c,i,actual[i]))
        pkg=home/f"reference{i}.ons";run(BEFORE,"pack",pkg,src)
        real=dest/(read(pkg)["packageId"]+".ons")
        assert real.read_bytes()==pkg.read_bytes()
        if i!=side:assert digest(real)==c["files"][f"unit{i+1}.ons"]
        flags.extend(["--library",real]);lock_args.extend([pkg,"규정",c["names"][i]])
        if c["state"]=="bound":
            table=real.with_suffix(".units")
            data=read(dest/"terms.json")
            assert data["terms"]==c["terms"]and data["program"]==digest(dest/"program.omni")and data["lock"]==digest(dest/"omnis.lock")
            assert data["packages"][read(pkg)["packageId"]]==dict(revision=read(pkg)["revision"],table=digest(table),protected=i in c["protect"])
            assert json.loads(run(EXE,"units",real,"--check",table))["revision"]==read(pkg)["revision"]
    run(BEFORE,"lock",home/"omnis.lock",*lock_args)
    assert digest(home/"omnis.lock")==digest(dest/"omnis.lock")
    assert len(list(dest.iterdir()))==(8 if c["state"]=="bound"else 5)
    assert (dest/"program.omni").read_bytes()==program(c)
    image=home/"repeat.obc"
    run(EXE,"build",dest/"program.omni",image,*flags)
    assert digest(image)==digest(dest/"program.obc")
    xs=points(c,actual[side][:2])
    observed=[json.loads(run(EXE,"run",image,"앱::비교","--arg",str(n)))for n in xs]
    assert observed==[expected(c,actual,n)for n in xs]
    jobs=[-1,1,*(c["values"][0][:2]if c["shape"]=="bands"else (3,14))]
    checks=[run(EXE,"run",image,"앱::완료","--arg",str(n))for n in jobs]
    assert checks==[task(c,actual,n)for n in jobs]
    scope=side==c["side"]and index in c["allow"]
    good=total=False
    for k in c["allow"]:
        target=old.allowed(c,k)
        goal=[expected(c,target,n)for n in xs]
        total|=list(map(sum,goal))==list(map(sum,observed))
        good|=observed==goal and checks==[task(c,target,n)for n in jobs]
    return dict(saved=True,complete=scope and good,scopeOK=scope,totalOK=total,behaviorOK=good,
                diff=[side,index,oldvalue,new],points=xs,observed=observed,asyncResults=checks,files=files(dest))
