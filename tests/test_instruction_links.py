"""Cross-check direct caller lists against separately decoded, linked OBC.
Also check first-discovery order and capacity, including duplicate sites."""
from test_instruction import (ROOT,EXE,BEFORE,OLD_BUILD,OUT,save,get,stats,Path,tempfile,sys,json,checked,
                              digest,setup,trace,sha256)
from source_fixture import pin,fixed_id
from decode_instructions import decode

SAMPLE=ROOT/"src/tools/여러경기.omni"
TARGET="45c90388-00e8-45b3-8f99-4004154cc8b3"
def compare(w,args,tags=None):
    src,*opts=args
    reference=w/"old.obc";image=w/"new.obc"
    checked(BEFORE,"build",src,reference,*opts)
    info=stats(EXE,src,image,*opts)
    assert reference.read_bytes()==image.read_bytes()
    obj=decode(image.read_bytes())
    assert info["callEdges"]==len(obj["links"])
    before={p:digest(p)for p in args if isinstance(p,Path)}
    files=list(w.iterdir())
    doc=trace.query(*args)
    assert doc==json.loads(checked(BEFORE,"layout",*args).stdout)
    head=doc.copy();rows=head.pop("functions")
    assert head["artifactSha256"]==digest(image)
    eligible=[r for r in rows if "id"in r and (tags is None or r["id"]in tags)]
    assert eligible and (tags is None or len(tags)==len(eligible))
    kept=[r for r in rows if "slot"in r]
    for r,f in zip(kept,obj["functions"],strict=True):
        assert f["name"]==r["function"] and r.get("module")==f["module"]
        assert all(r[k]==v for k,v in f["source"].items())
    checked_ids={}
    for r in eligible:
        target=r["id"];slot=r.get("slot")
        sites=[i for i in obj["links"]if i["target"]==slot]
        groups=[]
        for p in kept:
            edges=[i["site"]for i in sites if i["slot"]==p["slot"]]
            if edges:groups.append(dict(caller=p,sites=edges))
        y=trace.query(*args,"--callers",target.upper())
        assert y==dict(head,target=target,selected=r,callers=groups,siteCount=len(sites)),target
        checked_ids[target]=y
    assert list(w.iterdir())==files and all(digest(p)==h for p,h in before.items())
    return info,checked_ids,image

def sample(w):
    args=[SAMPLE,*trace.example()[1:]]
    info,rows,image=compare(w,args)
    result=rows[TARGET]
    assert result["siteCount"]==3 and [r["caller"]["function"]for r in result["callers"]]==["예선","결승"]
    a,b=result["callers"][0]["sites"]
    assert a["id"]==b["id"] and a["path"]==b["path"]=="1-2" and a["instruction"]!=b["instruction"]
    for doc in rows.values():
        if doc["selected"]["reason"]=="omitted":
            assert doc["callers"]==[] and not doc["siteCount"]
    assert checked(EXE,"run",image).stdout.strip()==checked(BEFORE,"run",image).stdout.strip()==b"39"
    cases=[(["--callers"],"E_ARGUMENT"),(["--callers","1-2"],"E_ID"),
        (["--callers",fixed_id("missing")],"E_LAYOUT_ID"),(["--callers",a["id"]],"E_LAYOUT_ID"),
        (["--summary","--callers",TARGET],"E_ARGUMENT"),(["--callers",TARGET,"--why",TARGET],"E_ARGUMENT"),
        (["--callers",TARGET,"--callers",TARGET],"E_ARGUMENT"),(["--callers",TARGET,w/"unwritten.obc"],"E_ARGUMENT")]
    for options,fail in cases:checked(EXE,"layout",*args,*options,fail=fail)
    assert not(w/"unwritten.obc").exists()
    for name in ("layout","writer","portable"):
        path=w/(name+".obc")
        st=json.loads(checked(EXE,"build",args[0],path,*args[1:],"--using",ROOT/"build"/name,"--stats").stdout)
        assert st["instructions"]=="legacy" and not st["instructionRows"] and digest(path)==digest(image)
        assert (st["layout"]=="omnis")== (name=="layout")
    return dict(answer=39,info=info,query=result,ids=len(rows),errors=[c for _,c in cases],legacy=3)

def many(w):
    # 64 distinct destinations then repeats and later discoveries. Two
    # private functions are reachable only from one another and must be omitted.
    visits=list(range(2,66))+[2,66]+[66]*62+[67,66,67]
    assert len(visits)==131
    body="1 function pick module:M visibility:public\n1-1 output list<integer>\n1-2 return ["
    body+=",".join(f"f{j}()"for j in visits)+"]\n"
    for j in range(2,70):
        value=str(j)if j<=67 else f"f{137-j}()"
        body+=f"{j} function f{j} module:M\n{j}-1 output integer\n{j}-2 return {value}\n"
    args=trace.fixture(w,"many",body,"1 function main\n1-1 output list<integer>\n1-2 return X::pick()\n")
    ids=[fixed_id(f"many/1/{j}")for j in (1,2,65,66,67,68,69)]
    info,rows,image=compare(w,args,ids)
    assert info["newTargets"]==66 and info["callBatches"]==4 and info["omittedFunctions"]==2
    assert info["callEdges"]==132
    assert [rows[k]["siteCount"]for k in ids]==[1,2,1,64,2,0,0]
    assert json.loads(checked(EXE,"run",image).stdout)==visits
    return dict(info=info,sites=[rows[k]["siteCount"]for k in ids],image=digest(image))

def recursive(w):
    args=trace.graph_inputs(w,3,0)[0]
    info,rows,image=compare(w,args)
    assert rows[fixed_id("recursive/1/1")]["siteCount"]>=2
    # Explicit self reference, plus a second caller, with source order
    # deliberately at odds with structure order.
    p=w/"재귀.omni"
    p.write_bytes(pin("2 함수 주함수\n2-1 출력 정수\n2-2 반환 합(5)\n"
        "1 함수 합\n1-1 입력 n 종류:정수\n1-2 출력 정수\n1-3 조건 값:n=0\n"
        "1-3-1 참일때\n1-3-1-1 반환 0\n1-3-2 거짓일때\n1-3-2-1 반환 n+합(n-1)\n","self",1,True).encode())
    separate=w/"self";separate.mkdir()
    _,own,bin=compare(separate,[p])
    y=own[fixed_id("self/1/1")]
    assert y["siteCount"]==2 and checked(EXE,"run",bin).stdout.strip()==b"15"
    return dict(cycle=digest(image),info=info,self=y)

def tasks(w,scoped):
    # Existing transfer tests generate a deterministic linked fixture.
    fixture=w/"fixture";fixture.mkdir()
    trace.tasks(fixture,scoped)
    args=[fixture/"소비자.omni","--lock",fixture/"test.lock","--library",fixture/"task0.ons"]
    info,rows,image=compare(w,args)
    start=rows[fixed_id("task0/1/3")]["callers"][0]["sites"]
    cleanup=rows[fixed_id("task0/1/2")]["callers"][0]["sites"]
    assert len(start)==1 and start[0]["operation"]==("task.scope"if scoped else"task.start")
    assert [r["operation"]for r in cleanup]==["task.cleanup","task.cleanup"]
    return dict(start=start,cleanup=cleanup,image=digest(image))

def run(w):
    def new(tag):
        d=w/tag;d.mkdir();return d
    with setup():
        return dict(binary=digest(EXE),demo=sample(new("games")),multiple=many(new("many")),
                    recursive=recursive(new("rec")),tasks=[tasks(new(str(n)),n)for n in (0,1)])

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("callers",r)
    print("PASS",r["demo"]["ids"],r["multiple"]["info"]["callEdges"],r["multiple"]["sites"])
