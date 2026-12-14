"""Check the standalone impact kernel, single-read edits and exact dependency paths."""
import argparse
from collections import Counter, deque
from copy import deepcopy
import json
from pathlib import Path
import random
import shutil
import tempfile
from zipfile import ZipFile

from test_build_annotations import ROOT,STAGE,FILES,EXE,TOOL,ok,execute,rejected,digest,pin,fixed_id,OUT as PREVIOUS

OUT=ROOT/"output/build-impact-0.23"
FRESH=ROOT/"build/omnis-impact-seed.exe"
EXAMPLE=ROOT/"tests/입장권.omni"
PRIOR=PREVIOUS/"OMNIS_연락처조회와입력경로_Windows-x64.zip"
def uid(p): return fixed_id("tickets/0/"+p)

def packed(work,case,text):
    src=work/(case+".omni")
    src.write_bytes(pin(text,case,0,True).encode())
    p=src.with_suffix(".ons")
    ok(TOOL,"pack",p,src)
    return p

def details(file,*args,exe=TOOL):
    return json.loads(ok(exe,"impact",file,json.loads(file.read_bytes())["revision"],*args))

def demo(work,out):
    pkg=packed(work,"tickets",EXAMPLE.read_text(encoding="utf8"))
    original=pkg.read_bytes()
    base=json.loads(original)
    rev=base["revision"]
    price,discount,statement=map(uid,("3-2","3-3","3-5"))
    reads=json.loads(ok(TOOL,"read-refs",pkg,statement))
    assert [r["target"]["id"] for r in reads["reads"]]==[price,price,uid("3-4")]
    assert reads["revision"]==rev
    summary=details(pkg,statement,"--read","1","--summary")
    selected=summary["read"]
    assert (selected["index"],selected["readsHere"],selected["readsTotal"])==(1,2,3)
    assert selected["declaration"]["selected"]["id"]==price
    assert summary["directCount"]==0 and selected["declaration"]["directCount"]==2
    assert summary["rootCount"]==selected["declaration"]["rootCount"]==3
    both=details(pkg,statement,"--read","1")
    full=both.pop("read")
    assert both==details(pkg,statement)
    assert {**full["declaration"],"revision":rev}==details(pkg,price)
    assert {r["id"] for r in full["declaration"]["directUses"]}=={statement,uid("3-4")}
    why=details(pkg,price,"--why",uid("1"))
    assert [x["node"]["id"] for x in why["steps"]]==[uid(k) for k in ("3-2","3","2-2","2","1-2","1")]
    unrelated=details(pkg,price,"--why",uid("4"))
    assert unrelated["status"]=="unrelated" and unrelated["steps"]==[]
    results={}
    for label,command,expected in (
        ("입장권",None,[10000]*3),
        ("한장할인",["replace-ref",statement,"1",price,discount],[10000,8000,10000]),
        ("한장고정",["replace-read-int",statement,"1",price,"8000"],[10000,8000,10000]),
        ("정가변경",["patch",price,"value","8000"],[8000]*3)):
        dest=pkg
        ref=deepcopy(base)
        wanted=EXAMPLE.read_text(encoding="utf8")
        if command:
            dest=work/(label+".ons")
            change=[command[0],pkg,rev,dest,*command[1:]]
            new=ok(TOOL,*change).decode().strip()
            assert new!=rev and ok(TOOL,*change).decode().strip()==new
            ref["revision"]=new
            records={n["id"]:n for n in ref["nodes"]}
            if label=="정가변경":
                records[price]["attributes"]["value"]=["integer","8000"]
                wanted=wanted.replace("값:10000","값:8000",1)
            else:
                records[statement]["attributes"]["value"][2][1]=["ref",discount] if label=="한장할인" else ["integer","8000"]
                wanted=wanted.replace("정가, 정가,","정가, "+("할인가" if label=="한장할인" else "8000")+",")
            for seed in (EXE,FRESH):
                check=work/(seed.stem+label+".ons")
                ok(seed,command[0],pkg,rev,check,*command[1:])
                assert check.read_bytes()==dest.read_bytes()
            rejected("E_REVISION",TOOL,"impact",dest,rev,statement,"--summary")
        assert json.loads(dest.read_bytes())==ref
        # Independently author the intended source and repack with identical identities.
        check=work/(label+"-check.omni")
        check.write_bytes(pin(wanted,"tickets",0,True).encode())
        known=check.with_suffix(".ons")
        ok(FRESH,"pack",known,check)
        assert known.read_bytes()==dest.read_bytes()
        img=work/(label+".obc")
        ok(TOOL,"build",dest,img)
        ok(TOOL,"check",img)
        assert json.loads(ok(TOOL,"run",img))==expected
        assert ok(TOOL,"run",img,"주차권").strip()==b"10000"
        assert json.loads(ok(EXE,"run",dest))==expected
        results[label]={"sha256":digest(dest),"obc":digest(img),"revision":ref["revision"],"value":expected,"parking":10000}
        (out/(label+".ons")).write_bytes(dest.read_bytes())
    assert len({v["sha256"] for v in results.values()})==4
    # Differentiating follow-up: only a reference follows a later change to the discount.
    for label,amount in (("입장권",10000),("한장할인",7000),("한장고정",8000),("정가변경",8000)):
        later=work/(label+"-later.ons")
        ok(TOOL,"patch",out/(label+".ons"),results[label]["revision"],later,discount,"value","7000")
        image=later.with_suffix(".obc")
        ok(TOOL,"build",later,image)
        ok(TOOL,"check",image)
        expected=results[label]["value"].copy()
        expected[1]=amount
        assert json.loads(ok(TOOL,"run",image))==expected
        assert json.loads(ok(FRESH,"run",later))==expected
        assert ok(TOOL,"run",image,"주차권").strip()==b"10000"
        results[label]["later"]=amount
    bad=work/"rejected.ons"
    fail=[]
    for expected,args in [
        ("E_PATCH",["impact",EXAMPLE,rev,statement]),
        ("E_REVISION",["impact",pkg,"0"*64,statement]),
        ("E_ID",["impact",pkg,rev,"3-5"]),
        ("E_ID",["impact",pkg,rev,price,"--why",fixed_id("missing")]),
        ("E_ARGUMENT",["impact",pkg,rev,price,"--why",statement,"--summary"]),
        ("E_ARGUMENT",["impact",pkg,rev,price,"--read","0","--read","1"]),
        ("E_ARGUMENT",["impact",pkg,rev,price,"--read"]),
        ("E_ARGUMENT",["impact",pkg,rev,price,"--summary","--summary"]),
        ("E_PATCH",["impact",pkg,rev,statement,"--read","3"]),
        ("E_PATCH",["impact",pkg,rev,statement,"--read","-1"]),
        ("E_PATCH",["impact",pkg,rev,statement,"--read","8"*80]),
        ("E_PATCH",["impact",pkg,rev,price,"--read","0"]),
        ("E_PATCH",["replace-ref",pkg,rev,bad,statement,"1",discount,price]),
        ("E_PATCH",["replace-read-int",pkg,rev,bad,statement,"0",discount,"1"]),
        ("E_REVISION",["replace-ref",pkg,"0"*64,bad,statement,"1",price,discount]),
        ("E_ID",["replace-ref",pkg,rev,bad,statement,"1",price,uid("4-2")]),
        ("E_TYPE",["replace-ref",pkg,rev,bad,statement,"1",price,uid("4")])]:
        rejected(expected,TOOL,*args)
        assert not bad.exists() and pkg.read_bytes()==original
        fail.append(expected)
    return {"summary":summary,"why":why,"unrelated":unrelated,"runs":results,"rejections":fail}

def graph_rows(graph,origin):
    q=deque([origin]); found={origin:(None,0)}
    while q:
        x=q.popleft()
        for y in graph[x-1]:
            if y not in found:
                found[y]=(x,found[x][1]+1)
                q.append(y)
    return found

def kernels():
    def solve(graph,origin):
        return ok(TOOL,"run",STAGE/"contracts.obc","원문::영향경로","--arg",json.dumps(graph,separators=(",",":")),"--arg",str(origin)).decode().strip()
    cases=[([[1]],1),([[2,3],[4],[4],[1]],1),([[3,2,3],[4],[4],[]],1),([[],[],[]],3)]
    randomizer=random.Random(431)
    for i in range(36):
        size=3+i
        edges=[[randomizer.randrange(1,size+1) for _ in range(randomizer.randrange(0,7))] for _ in range(size)]
        cases.append((edges,randomizer.randrange(1,size+1)))
    visited=0
    for graph,origin in cases:
        found=graph_rows(graph,origin)
        steps=[f"원문::영향단계(item: {item}, previous: "+("없음" if prev is None else f"있음({prev})")+f", distance: {depth})"
               for item,(prev,depth) in found.items()]
        actual=solve(graph,origin)
        assert actual=="성공(["+", ".join(steps)+"])",(graph,origin,actual)
        visited+=len(found)
    for graph,origin,code in (([],1,"ORIGIN"),([[]],0,"ORIGIN"),([[0]],1,"EDGE"),([[2]],1,"EDGE")):
        assert solve(graph,origin)==f'실패("E_IMPACT_{code}")'
    return {"cases":len(cases),"visited":visited,"invalid":4}

def compare(pkg):
    base=json.loads(pkg.read_bytes())
    nodes={n["id"]:n for n in base["nodes"]}
    parent={v["id"]:n["id"] for n in nodes.values() for v in n["children"]}
    locations=json.loads(ok(TOOL,"locate",pkg))
    ordered=[r["id"] for r in locations["statements"]]
    deps={}
    for key in ordered:
        prior=json.loads(ok(EXE,"impact",pkg,key))
        actual=details(pkg,key)
        assert prior==actual,(pkg,key,prior,actual)
        deps[key]=actual
    # Count every individual read independently with the previous seed API.
    # This includes locations that the declaration graph deliberately deduplicates.
    reads={k:json.loads(ok(EXE,"read-refs",pkg,k))["reads"] for k in ordered}
    totals=Counter(r["target"]["id"] for stmt in reads.values() for r in stmt)
    counts={"statements":len(ordered),"edges":0,"rootChecks":0,"explanations":0,"valueReads":0}
    for i,key in enumerate(ordered):
        answer=deps[key]
        for j,operand in enumerate(reads[key]):
            assert operand["index"]==j
            target=operand["target"]["id"]
            data=details(pkg,key,"--read",str(j),"--summary")
            assert data["selected"]==answer["selected"] and data["revision"]==base["revision"]
            read=data["read"]
            assert read["index"]==j and read["readsTotal"]==totals[target]
            assert read["readsHere"]==sum(x["target"]["id"]==target for x in reads[key])
            assert read["declaration"]["selected"]==deps[target]["selected"]
            for section,ref in ((data,answer),(read["declaration"],deps[target])):
                assert section["rootCount"]==len(ref["affectedRoots"])
                assert section["directCount"]==len(ref["directUses"])
            counts["valueReads"]+=1
        direct=[r["id"] for r in answer["directUses"]]
        assert len(direct)==len(set(direct))
        counts["edges"]+=len(direct)
        def edges(item):
            return ([parent[item]] if item in parent else [])+[v["id"] for v in deps[item]["directUses"]]
        prev={key:None}; work=deque([key])
        while work:
            src=work.popleft()
            for dst in edges(src):
                if dst not in prev:
                    prev[dst]=src
                    work.append(dst)
        roots=[n["id"] for n in answer["affectedRoots"]]
        assert set(roots)==set(prev).intersection(base["roots"])
        counts["rootChecks"]+=len(roots)
        if i%3==0 or key in base["roots"]:
            for dest in dict.fromkeys([next(reversed(prev)),ordered[(i+4)%len(ordered)]]):
                info=details(pkg,key,"--why",dest)
                assert info["selected"]==answer["selected"] and info["destination"]==deps[dest]["selected"]
                assert info["revision"]==base["revision"]
                chain=[]
                if dest in prev:
                    p=dest
                    while p is not None:
                        chain.append({"node":deps[p]["selected"],"via":"start" if prev[p] is None else
                                      "parent" if parent.get(prev[p])==p else "reference"})
                        p=prev[p]
                assert info["steps"]==chain[::-1]
                assert info["status"]==("reached" if chain else "unrelated")
                counts["explanations"]+=1
    return {"sha256":digest(pkg),**counts}

def corpus(work,out):
    docs={}
    for path in [out/"입장권.ons",PREVIOUS/"연락처조회.ons",ROOT/"output/build-types-0.23/두좌표.ons"]:
        docs[path.name]=compare(path)
        print("PASS",path.name,docs[path.name],flush=True)
    for name in ["records/선수","tasks/한칸전달","control/라운드판정","tasks/화면닫기"]:
        src=ROOT/"examples"/(name+".omni")
        pkg=packed(work,src.stem,src.read_text(encoding="utf8"))
        docs[name]=compare(pkg)
        print("PASS",name,docs[name],flush=True)
    cycle=packed(work,"cycle","""1 function a
1-1 output integer
1-2 return b()
2 function b
2-1 output integer
2-2 return a()
3 function c
3-1 output integer
3-2 return a()+b()+a()
4 function d
4-1 output integer
4-2 return c()
""")
    docs["cycle"]=compare(cycle)
    variable=packed(work,"writes","""1 function main
1-1 output integer
1-2 var x type:integer value:1
1-3 set target:x value:8
1-4 set target:x value:x+x
1-5 return x
""")
    docs["writes"]=compare(variable)
    counts=details(variable,fixed_id("writes/0/1-4"),"--summary","--read","0")["read"]
    assert counts["declaration"]["directCount"]==3 and (counts["readsHere"],counts["readsTotal"])==(2,3)
    assert not json.loads(ok(TOOL,"read-refs",variable,fixed_id("writes/0/1-3")))["reads"]
    rejected("E_PATCH",TOOL,"impact",variable,json.loads(variable.read_bytes())["revision"],
             fixed_id("writes/0/1-3"),"--read","0")
    assert ok(EXE,"run",variable).strip()==b"16"
    return docs

def corrupt(work,out):
    pkg=out/"입장권.ons"
    rev=json.loads(pkg.read_bytes())["revision"]
    stage=work/"corrupt"
    stage.mkdir()
    for file in FILES:
        if file!="contracts.obc": shutil.copyfile(STAGE/file,stage/file)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    def check(code):
        rejected(code,stage/FILES[0],"impact",pkg,rev,uid("3-2"))
    with ZipFile(PRIOR) as archive:
        (stage/"contracts.obc").write_bytes(archive.read("contracts.obc"))
        check("E_IMPACT_PROFILE")
    tests={"origin":("item:origin,distance:0","item:origin,distance:1"),
           "missing":("조건값:pos<=목록.길이(queue)","조건값:pos<목록.길이(queue)"),
           "wrong":("previous:있음(step.item)","previous:있음(origin)"),
           "repeat":("영향단계(item:dst,","영향단계(item:origin,"),
           "badQueue":("영향단계(item:dst,","영향단계(item:0,"),
           "out":("previous:있음(step.item)","previous:있음(0)"),
           "refused":('529-11 반환 성공(queue)','529-11 반환 실패("E_TEST")')}
    result={}
    for name,(before,after) in tests.items():
        assert body.count(before)==1
        broken=work/(name+".omni")
        broken.write_bytes(body.replace(before,after).encode())
        image=broken.with_suffix(".obc")
        ok(FRESH,"build",broken,image)
        shutil.copyfile(image,stage/"contracts.obc")
        result[name]="E_BIND_PROFILE" if name=="out" else "E_IMPACT_PROFILE"
        check(result[name])
    return {"previousRejectedForImpact":True,"mutants":result}

def stress(work,size):
    # Compilation does not execute the chain; no need to change the call stack limit.
    text="".join(f"{i} function f{i}\n{i}-1 output integer\n{i}-2 return "+(f"f{i-1}()" if i>1 else "1")+"\n" for i in range(1,size+1))
    f=packed(work,"chain"+str(size),text)
    first=fixed_id(f"chain{size}/0/1")
    last=fixed_id(f"chain{size}/0/{size}")
    summary=details(f,first,"--summary")
    assert summary["rootCount"]==size and summary["directCount"]==1
    route=details(f,first,"--why",last)
    assert len(route["steps"])==size*2-1 and route["steps"][-1]["node"]["id"]==last
    assert details(f,first)==json.loads(ok(EXE,"impact",f,first))
    return {"size":size,"sha256":digest(f),"steps":len(route["steps"])}

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        result={"toolSha256":{f:digest(STAGE/f) for f in FILES},"seed":digest(EXE),"freshSeed":digest(FRESH),
                "prior":digest(PRIOR),"source":digest(EXAMPLE)}
        result["demo"]=demo(work,out)
        print("PASS demo",flush=True)
        result["kernels"]=kernels()
        print("PASS",result["kernels"],flush=True)
        result["faults"]=corrupt(work,out)
        print("PASS",result["faults"],flush=True)
        result["stress"]=[stress(work,k) for k in (97,512,1365)]
        print("PASS",result["stress"],flush=True)
        result["corpus"]=corpus(work,out)
        (out/"impact.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS impact")
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    main(parser.parse_args().out)
