"""Rebuild the same artifacts with old and new tools. Oracle uses a graph of
our own construction, not the compiler's output, to compute expected parents."""
from test_layout import (ROOT,SOURCE,EXE,OUT,BEFORE,PRIOR,base,stats,save,read,Path,tempfile,sys,json,
                         digest,checked,calls,sha256)
from source_fixture import fixed_id,pin
from collections import deque,Counter
from random import Random
from review_restore import Counts
from review_fold_file import sample
from itertools import product

SEED=ROOT/"build/omnis.exe"
def query(*args):
    return json.loads(checked(EXE,"layout",*args).stdout)

def example():
    return [calls.START,"--lock",calls.LOCK,"--library",calls.LIB]

def compare(w,args):
    before={p:digest(p)for p in args if isinstance(p,Path)}
    original={p.name for p in w.iterdir()}
    info=query(*args)
    assert info["format"]=="omnis-layout/1"
    compact=query(*args,"--summary")
    assert compact=={k:v for k,v in info.items()if k!="functions"}
    assert original=={p.name for p in w.iterdir()}
    assert all(digest(p)==h for p,h in before.items())
    src,*options=args
    old=w/"ref.obc";new=w/"new.obc"
    checked(BEFORE,"build",src,old,*options)
    s=stats(EXE,src,new,*options)
    assert old.read_bytes()==new.read_bytes() and digest(new)==info["artifactSha256"]
    assert (s["entryRoots"],s["keptFunctions"],s["omittedFunctions"],s["keptLocations"],s["omittedLocations"])==tuple(
        info[k]for k in ("roots","kept","omitted","locations","removedLocations"))
    assert len(info["functions"])==info["kept"]+info["omitted"]
    assert [f["slot"]for f in info["functions"]if "slot"in f]==list(range(1,info["kept"]+1))
    return info,s,new

def fixture(w,name,body,source):
    p=calls.packaged(w,body,name)
    lock=w/"test.lock";checked(SEED,"lock",lock,p,"M","X")
    a=w/"소비자.omni";a.write_bytes(source.encode())
    return [a,"--lock",lock,"--library",p]

def follow(args,doc,row):
    trace=query(*args,"--why",row["id"].upper())
    path=trace.pop("path")
    assert trace.pop("target")==row["id"]
    assert trace=={k:v for k,v in doc.items()if k!="functions"}
    assert path[-1]==row and "via"not in path[0]
    assert all(p==doc["functions"][p["declaration"]-1]for p in path)
    assert all(b["via"]["from"]==a["declaration"]for a,b in zip(path,path[1:]))
    return path

def league(w):
    args=example();d,s,bin=compare(w,args)
    assert checked(EXE,"run",bin).stdout.strip()==b"12"
    rows=d["functions"]
    assert [r["reason"]for r in rows]==["local","import","omitted","omitted","referenced","omitted"]
    paths=[follow(args,d,r)for r in rows[1:]]
    assert [f["function"]for f in paths[3]]==["계산","보너스"]
    assert paths[3][-1]["via"]["path"]=="2-3"and paths[3][-1]["slot"]==3
    assert paths[2][0]["function"]=="보너스"and "slot"not in paths[2][0]
    assert s["movedCalls"]==1 and s["omittedLocations"]==12
    missing=fixed_id("no function")
    errors=[]
    for extra,code in [(["--why",missing],"E_LAYOUT_ID"),(["--why","1-1"],"E_ID"),
          (["--why",paths[3][-1]["via"]["id"]],"E_LAYOUT_ID"),(["--why"],"E_ARGUMENT"),
          (["--summary","--why",missing],"E_ARGUMENT"),(["--summary","--summary"],"E_ARGUMENT"),
          (["--rv64"],"E_ARGUMENT"),(["--using",EXE.parent],"E_ARGUMENT"),([w/"never.obc"],"E_ARGUMENT")]:
        checked(EXE,"layout",*args,*extra,fail=code);errors.append(code)
        assert not (w/"never.obc").exists()
    for key,folder,writer in [("writer",BEFORE.parent,"omnis"),("portable",ROOT/"build/portable","legacy")]:
        if key=="writer":folder=ROOT/"build/writer"
        p=w/(key+".obc")
        obj=json.loads(checked(EXE,"build",args[0],p,*args[1:],"--using",folder,"--stats").stdout)
        assert obj["layout"]=="legacy"and obj["writer"]==writer and digest(p)==digest(bin)
    return dict(full=d,selected=paths[3],errors=errors,legacy=2,stats=s)

def reordered(w):
    f=w/"오류위치.omni"
    f.write_bytes(pin('2 함수 주함수\n2-2 반환 분할()\n2-1 출력 분수\n1-2 반환 1 / 0\n1-1 출력 분수\n1 함수 분할\n',"bad",1,True).encode())
    d,s,bin=compare(w,[f])
    assert [(r["location"],r["line"])for r in d["functions"]]==[(6,7),(1,2)]
    errors=[checked(exe,*args,fail="E_ZERO_DIVIDE").stderr for exe,args in
            [(BEFORE,["go",f]),(EXE,["go",f]),(EXE,["run",bin])]]
    assert len(set(errors))==1 and fixed_id("bad/1/1-2").encode()in errors[0]and b":5 [1-2]"in errors[0]
    return dict(view=d,error=errors[0].decode().strip())

def tasks(w,scope):
    body=(ROOT/"examples/tasks/정리순서.omni").read_text("utf8")
    # Place an unused declaration before both callbacks to force relocation.
    import re
    body=re.sub(r"^([123])",lambda m:str(int(m[1])+1),body,flags=re.M)
    body="1 함수 제외 모듈:M\n1-1 출력 정수\n1-2 반환 4\n"+body
    body=body.replace("2 함수 반납","2 함수 반납 모듈:M").replace("3 함수 화면","3 함수 화면 모듈:M")
    body=body.replace("4 함수 주함수","4 함수 공개실행 모듈:M 범위:공개")
    if not scope:body=body.replace("작업.구역(","작업.시작(")
    source="1 함수 주함수\n1-1 출력 결과<선택<목록<작업.작업문제>>,작업.시작실패>\n1-2 반환 X::공개실행()\n"
    args=fixture(w,"task0",body,source)
    d,s,bin=compare(w,args)
    path=follow(args,d,next(r for r in d["functions"]if r.get("id")==fixed_id("task0/1/2")))
    assert [r["via"]["operation"]for r in path[1:]]==["task.scope"if scope else "task.start","task.cleanup"]
    assert s["movedCalls"]==4 and s["omittedFunctions"]==1
    a=checked(EXE,"run",bin).stdout
    assert a==checked(BEFORE,"run",w/"ref.obc").stdout
    return dict(path=path,stats=s,value=a.decode().strip())

def graph_inputs(w,n,salt):
    # M::node1 is public. Every third private node is in an unreachable
    # component. Every active node can recurse, but n=0 terminates each call.
    rng=Random(n+salt*101)
    chosen=[j for j in range(1,n+1)if j%3!=0]
    unused=[j for j in range(1,n+1)if j%3==0]
    edges={};body=[]
    for j in range(1,n+1):
        public=" visibility:public"if j==1 else ""
        pool=unused if j in unused else chosen
        left=pool[(pool.index(j)+1)%len(pool)]
        right=rng.choice(pool)
        edges[j]=(left,right)
        body.append(f"{j} function f{j} module:M{public}\n{j}-1 input n type:integer\n{j}-2 output integer\n"
          f"{j}-3 if n=0\n{j}-3-1 then\n{j}-3-1-1 return {j}\n{j}-3-2 else\n"
          f"{j}-3-2-1 return f{left}(n-1)+f{right}(n-1)\n")
    rng.shuffle(body)
    source="1 function main\n1-1 output integer\n1-2 return X::f1(3)\n"
    return fixture(w,"recursive","".join(body),source),chosen,unused,edges

def graph(w,n,salt,cost):
    args,chosen,unused,edges=graph_inputs(w,n,salt)
    d,s,bin=compare(w,args)
    parents={1:None};q=deque([1])
    while q:
        j=q.popleft()
        for child in edges[j]:
            if child not in parents:parents[child]=j;q.append(child)
    assert set(parents)==set(chosen)
    sequence=sorted(range(1,n+1),key=lambda j:fixed_id(f"recursive/1/{j}"))
    assert [node["id"]for node in read(args[-1])["nodes"] if node["kind"]=="function"]==[
        fixed_id(f"recursive/1/{j}")for j in sequence]
    numbers={j:i+2 for i,j in enumerate(sequence)}
    kept_order=[j for j in sequence if j in chosen]
    for j,r in zip(sequence,d["functions"][1:],strict=True):
        assert r["id"]==fixed_id(f"recursive/1/{j}") and r["function"]==f"f{j}"
        if j in unused:
            assert r["reason"]=="omitted" and "slot"not in r and "location"not in r
            assert r["id"].encode()not in bin.read_bytes()
        else:
            assert r["slot"]==kept_order.index(j)+2 and r["id"].encode() in bin.read_bytes()
            if j!=1:assert r["via"]["from"]==numbers[parents[j]]
    far=next(reversed(parents));target=d["functions"][numbers[far]-1]
    path=follow(args,d,target)
    def oracle(i,depth):return i if not depth else sum(oracle(k,depth-1)for k in edges[i])
    expected=oracle(1,3)
    assert int(checked(EXE,"run",bin).stdout)==expected
    measured={}
    for k,extra in [("all",[]),("target",["--why",target["id"]]),("summary",["--summary"])]:
        code,out,err,usage=sample([EXE,"layout",*args,*extra])
        assert not code and not err and json.loads(out)["artifactSha256"]==digest(bin)
        msg=json.dumps(dict(command=["layout",*[p.name if isinstance(p,Path)else p for p in args],*extra],
                    reply=json.loads(out)),ensure_ascii=False,separators=(",",":"))
        measured[k]=dict(bytes=len(msg.encode()),tokens=cost(msg),**usage)
    return dict(n=n,salt=salt,value=expected,pathLength=len(path),stats=s,measured=measured,
                input=digest(args[0]),library=digest(args[-1]),image=digest(bin),target=target["id"])

def run(w):
    def new(k):
        p=w/k;p.mkdir();return p
    result=dict(binary=digest(EXE),league=league(new("league")),reordered=reordered(new("reordered")))
    result["task"]=[tasks(new("scope"+str(i)),bool(i))for i in range(2)]
    cost=Counts()
    result["recursive"]=[graph(new(f"{n}-{s}"),n,s,cost)for n,s in product((3,24,97),range(3))]
    return result

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("trace",r)
    print("PASS",r["reordered"]["error"],len(r["recursive"]))
