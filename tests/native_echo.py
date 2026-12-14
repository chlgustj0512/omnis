"""Independent coverage and identity checks on held-out, duplicate and boundary inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import product
from hashlib import sha256
import json,sys,subprocess
import trial_echo as t
from trial_echo import read,seal,digest,ROOT,OUT
from native_public import rows_args

EXE=OUT/"omnis.exe"
RULE=ROOT/"src/trace/경로.omni"
LIB=OUT/"경로.obc"
MUSEUM=t.prior.prev.prev.OUT/"전시요금.ons"
BOOK=ROOT/"src/tools/묶음검산.omni"

def run(*args,exe=EXE,code=None):
    p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=65)
    if code:
        assert p.returncode==(3 if code=="E_RESOURCE" else 2) and not p.stdout and f" {code}:" in p.stderr.decode(),(args[:3],code,p.returncode,p.stderr[:120])
        if code=="E_RESOURCE":assert "65536" in p.stderr.decode()
        return
    assert not p.returncode and not p.stderr,(args[:3],p.returncode,p.stderr.decode()[:240])
    return p.stdout

def command(p,x):
    return (p,read(p)["revision"],x,digest(x))

def pin(p,x,rows):
    run("pin-examples",p,read(p)["revision"],x,*rows_args(rows))

def pack(src,p):
    run("pack",p,src)

def index(package):
    data={n["id"]:n for n in package["nodes"]}
    paths={}
    def walk(key,owner,path):
        assert key not in paths
        paths[key]=(owner,path,data[key]["kind"])
        for k,r in enumerate(data[key]["children"],1):
            walk(r["id"],owner,f"{path}-{k}")
    for i,key in enumerate(package["roots"],1):walk(key,data[key],str(i))
    assert set(paths)==set(data)
    return paths

def checked(p,x):
    args=command(p,x)
    before=digest(p)
    raw=run("trace-examples",*args)
    assert raw==run("trace-examples",*args)
    doc=json.loads(raw)
    trace=doc.pop("trace")
    normal=run("run-examples",*args)
    assert normal==run("run-examples",*args,exe=t.EXE)
    assert doc==json.loads(normal) and doc["revision"]==args[1] and doc["examplesSha256"]==args[3]
    assert before==digest(p) and digest(x)==args[3]
    assert trace["format"]=="omnis-visited-statements/1"
    assert trace["columns"]==["case","instructions","literalLoads"]
    paths=index(read(p))
    seen=set();pairs=0;covered=set()
    for item in trace["statements"]:
        key=item["id"]
        owner,path,_=paths[key];a=owner["attributes"]
        assert owner["kind"]=="function" and (path,owner["id"],a["name"],a.get("module"))==(
            item["path"],item["functionId"],item["function"],item.get("module"))
        assert key not in seen and item["visits"]
        seen.add(key)
        last=0
        for k,n,loads in item["visits"]:
            assert last<k<=len(doc["results"]) and n>=1 and 0<=loads<=n
            last=k;covered.add(k);pairs+=1
    assert pairs==trace["pairs"] and covered==set(range(1,len(doc["results"])+1))
    doc["trace"]=trace
    return doc

def matrix(doc,loads=False):
    return [[j for j,n,l in row["visits"] if l or not loads] for row in doc["trace"]["statements"]]

def sample():
    doc=checked(MUSEUM,MUSEUM.with_suffix(".examples"))
    reached={r["module"]:[v[0] for v in r["visits"]] for r in doc["trace"]["statements"] if r["function"]=="기본요금"}
    assert reached=={"특별":[4,6],"일반":[3,5]}
    assert len(set(r["beforeState"] for r in doc["results"]))==1
    return doc

def filtering(doc):
    modes=["include","exclude","any"]
    codes=["포함","제외","무관"]
    cases=[]
    expect=[]
    def toarg(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"))
    for loads in [False,True]:
        rows=matrix(doc,loads)
        for i,bits in enumerate(product(range(3),repeat=6)):
            wanted={j for j,v in enumerate(bits,1) if v==0}
            extra={j for j,v in enumerate(bits,1) if v==1}
            selected=[k for k,m in enumerate(rows,1) if wanted<=set(m) and extra.isdisjoint(m)]
            flags=[(modes if (i+j)%2 else codes)[v] for j,v in enumerate(bits)]
            cases.append(("경로::선별" if i%2 else "경로::selectVisits",[toarg(flags),toarg(rows)]))
            expect.append(f"성공({selected})")
    positive=len(cases)
    for flags,rows,result in [
        ([],[],"성공([])"),([], [[],[]],"성공([1, 2])"),(["any"]*128,[[1,127,128]],"성공([1])"),
        (["include"],[[1,1]],'실패("E_VISIT_ORDER")'),(["무관"]*3,[[3,1]],'실패("E_VISIT_ORDER")'),
        (["제외"],[[1,2]],'실패("E_VISIT_INDEX")'),(["포함"],[[0]],'실패("E_VISIT_INDEX")'),
        (["무관"],[[-1]],'실패("E_VISIT_INDEX")'),(["bad"],[],'실패("E_VISIT_RULE")')]:
        cases.append(("경로::선별",[toarg(flags),toarg(rows)]))
        expect.append(result)
    got=[]
    for start in range(0,len(cases),24):
        batch=cases[start:start+24]
        doc=json.loads(run("run-many",LIB,*rows_args(batch)))
        assert doc["imageSha256"]==digest(LIB)
        assert [(x["entry"],x["args"]) for x in doc["results"]]==batch
        got.extend(x["value"] for x in doc["results"])
    assert got==expect,next((j,u,v)for j,(u,v)in enumerate(zip(got,expect))if u!=v)
    return dict(perMode=positive//2,modes=2,boundary=len(cases)-positive,checked=len(got),
                outputs=sha256(toarg(got).encode()).hexdigest())

def variants(w):
    p=w/"검산.ons";x=w/"검산.examples"
    pack(BOOK,p)
    requests=[("검산::판독",[x,y]) for x,y in (("참","0"),("거짓","0"),("논리.모름","0"),("참","-1"))]
    requests+=[("검산::누적",[a]) for a in ("[4,8,9]","[]","[9]","[4,8,9]")]
    pin(p,x,requests)
    doc=checked(p,x)
    assert [r["before"] for r in doc["results"]]==['성공(확인(있음(0)))','성공(확인(없음))','성공(미확인("대기"))','실패("범위 밖")','21','0','9','21']
    assert len({r["beforeState"] for r in doc["results"][:4]})==4
    paths=index(read(p))
    returns=[item for item in doc["trace"]["statements"] if item["function"]=="판독" and paths[item["id"]][2]=="return"]
    assert sorted([n for n,_,_ in item["visits"]] for item in returns)==[[1],[2],[3],[4]]
    inner,=[item for item in doc["trace"]["statements"] if item["function"]=="누적" and len(item["path"].split("-"))==3]
    first,one,dup=inner["visits"]
    assert first[0]==5 and one[0]==7 and dup[0]==8 and first[1:]==dup[1:]
    assert first[1]==one[1]*3 and one[2]==0
    return doc

def boundaries(w):
    p=w/"크기.ons";x=w/"크기.examples";src=w/"크기.omni"
    src.write_text("1 함수 반복확인\n1-1 출력 정수\n1-2 변수 합 종류:정수 값:0\n"+
        "".join(f"1-{k+3} 바꾸기 대상:합 값:합+1\n" for k in range(510))+"1-513 반환 합\n",encoding="utf8")
    pack(src,p)
    rows=[("반복확인",[])]*128
    pin(p,x,rows)
    doc=checked(p,x)
    assert doc["trace"]["pairs"]==65536
    assert len(doc["results"])==128 and all(x["before"]=="510" for x in doc["results"])
    # Exceed the limit by one visited statement per example. No partial report.
    other=w/"넘침.omni";q=w/"넘침.ons";y=w/"넘침.examples"
    other.write_text(src.read_text("utf8").replace("1-513 반환 합","1-513 바꾸기 대상:합 값:합+1\n1-514 반환 합"),encoding="utf8")
    pack(other,q);pin(q,y,rows)
    run("trace-examples",*command(q,y),code="E_RESOURCE")
    assert json.loads(run("run-examples",*command(q,y)))["results"][-1]["before"]=="511"
    return dict(exact=65536,over=65664,refusal="E_RESOURCE",normalStillRuns=True)

def check():
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="경로 시험 ") as tmp:
        w=Path(tmp)
        image=w/"경로.obc"
        run("build",RULE,image)
        assert digest(image)==digest(LIB)
        doc=sample()
        rules=filtering(doc)
        variant=variants(w)
        a,r,x,h=command(MUSEUM,MUSEUM.with_suffix(".examples"))
        bad=w/"잘못.examples";bad.write_bytes(x.read_bytes()+b" ")
        for args,code in [([a,r,x],"E_ARGUMENT"),([a,r,x,"0"*64],"E_EXPECT"),([a,r,bad,h],"E_EXPECT"),
                          ([a,"0"*64,x,h],"E_REVISION"),([a,r,bad,digest(bad)],"E_PACKAGE"),
                          ([a,r,x,h,"--changed-entries","1"],"E_ARGUMENT")]:
            run("trace-examples",*args,code=code)
        wrong=w/"다른프로젝트.examples"
        wrong.write_bytes(x.read_bytes().replace(read(x)["packageId"].encode(),read(a)["roots"][0].encode()))
        run("trace-examples",a,r,wrong,digest(wrong),code="E_EXAMPLES")
        sizes=boundaries(w)
        return dict(executable=digest(EXE),previous=digest(t.EXE),rules=rules,maximum=sizes,
            museum=doc["trace"]["pairs"],variants=variant["trace"]["pairs"],rejected=7,library=digest(LIB))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    path=OUT/"native.json"
    if "--record" in sys.argv and not path.exists():seal(path,doc)
    assert read(path)==doc
    print("PASS",doc)
