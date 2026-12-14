"""Check demand pruning with full small domains and effects in ignored results."""
from test_build_demand import *
from test_build_logic import effects

def source(n,condition,*,logic=False,arm=1,body=()):
    opts={f"b{i}":"logic" if logic else "boolean" for i in range(n)}
    copies=[f"const c{i} value:b{i}" for i in range(n)]
    compare=[f"const same{i} value:c{i} = b{i}" for i in range(n)]
    rows=[start,*copies,*compare,*body]
    return main_fn(opts,[*rows,branch(condition,arm,logic,"3-"+str(n+len(rows)+2))])

def programs():
    # The exact same wide9 source as #34, this time without sampling.
    for n in (3,7,9,16):
        end=n-1
        sample=[(0,)*n,(1,)*n,(1,)+(0,)*end,(0,)+(1,)*end]
        def code(name,cond,args,want,fn):
            return name+str(n),source(n,cond),args,want,[int(fn(x)) for x in args]
        if n in (9,16):
            args=list(product(range(2),repeat=n)) if n==9 else sample
            assert source(n,f"b0 = b{end}")==saturated(n)
            yield code("wide",f"b0 = b{end}",args,"mixed",lambda bits:bits[0]==bits[-1])
        yield code("equal",f"b{end} = b{end}",sample,"wait",lambda bits:True)
        yield code("alias",f"c{end} != b{end}",sample,"drop",lambda bits:False)
        yield code("needed",f"same{end}",sample,"wait",lambda bits:True)
        if n<=9:
            # Real dependence on every saved comparison. The split budget
            # remains binding and must never turn a mixed result into a proof.
            cond=" and ".join(f"same{i}" for i in range(n))+f" and (b0 = b{end})"
            yield code("all",cond,sample,"mixed",lambda bits:bits[0]==bits[-1])
    for arm in (0,1,2):
        args=list(product(range(3),repeat=4))
        src=source(4,"same3",logic=True,arm=arm)
        yield f"tri{arm}",src,args,("drop","mixed","mixed")[arm],[int((2 if x[-1]==2 else 1)==arm) for x in args]
    cases=[
      ("deadBefore",["const ignore value:not (flag != flag)"],"flag = flag","wait",[1,1]),
      ("deadInside",["const old value:flag","const ignore value:(flag = old)"],"old != flag","drop",[0,0]),
      ("deadAfter",["const old value:flag","const eq value:old = flag","const ignore value:flag"],"eq","wait",[1,1]),
      ("replaced",["var tmp type:boolean value:flag","set target:tmp value:false"],"tmp = flag","mixed",[1,0]),
      ("writtenBranch",["var tmp type:boolean value:flag",
                "조건 값:flag\n3-5-1 참일때\n3-5-1-1 set target:tmp value:false\n3-5-2 거짓일때"],"tmp","drop",[0,0]),
      ("acrossLoop",["var r type:boolean value:false",
                "loop mode:times count:2\n3-5-1 set target:r value:flag\n3-5-2 const skip value:flag=flag"],"r = flag","wait",[1,1]),
      ("backEdge",["var r type:boolean value:flag",
                "loop mode:times count:3\n3-5-1 const ignore value:r=flag\n3-5-2 set target:r value:not r"],"r = flag","drop",[0,0]),
      ("skipFault",["const ignore value:((flag or (not flag)) or ((1%0)=1))"],"flag","mixed",[0,1]),
      ("nested",["const skip value:((flag = (not flag)) != (flag != flag))","const old value:not flag"],"old = flag","drop",[0,0])]
    for name,rows,cond,want,reads in cases:
        src=main_fn({"flag":"boolean"},[start,*rows,branch(cond,1,False,"3-"+str(len(rows)+4))])
        yield name,src,[(0,),(1,)],want,reads
    helper="4 function consume"+next(effects())[1].split("4 function consume")[1]
    for op,reads in (("and",[0,1]),("or",[1,0])):
        src=main_fn({"flag":"boolean"},[start,f"const ignore value:(flag {op} consume(h:x))","return ok(9)"])+helper
        yield "effect"+op,src,[(0,),(1,)],"mixed",reads

def collect(w):
    old=rel.previous(w)
    results={}
    for name,src,args,want,reads in programs():
        p=packed(w,name,src);b=w/(name+".obc")
        record=check_one(w,p,name,old,[want],run=False)
        f=record["flow"];assert f["scanComplete"]
        if name.startswith("wide"):
            assert not f.get("truthSplits") and not f.get("mergedReads")
            assert f["scanStates"]<record["before"]["scanStates"]
        if name.startswith(("equal","alias","needed","tri")):
            assert f.get("truthSplits")==1 and not f.get("mergedReads"),(name,f)
        if name in ("all7","all9"):
            assert f["truthSplits"]==64 and f["mergedReads"]>0
        if name=="wide9":
            assert record["before"]==rel.prior("reread")["groups"]["stress"]["wide9"]["flow"]
        runs=[actual(b,old,f,x) for x in args]
        assert [r["reads"] for r in runs]==[[v] for v in reads],name
        if name.startswith("effect"):assert all(r["answer"]=="성공(9)" for r in runs)
        elif name.startswith("tri"):assert all(r["answer"]==("성공(12)" if r["inputs"][-1]==2 else "성공(11)") for r in runs)
        else:assert all(r["answer"]==f"성공({10+v})" for r,v in zip(runs,reads,strict=True))
        results[name]={**record,"runs":runs}
        if name in ("wide9","wide16","tri2"):print("PASS",name,len(runs),f["scanStates"],flush=True)
    src=main_fn({"flag":"boolean"},[start,"const ignore value:(flag and ((1%0)=1))","return ok(9)"])
    p=packed(w,"ignoredError",src)
    record=check_one(w,p,"ignoredError",old,["review"],run=False)
    f=record["flow"]
    assert not f["scanComplete"] and f["sites"][0]["reason"]=="zero-divisor"
    b=w/"ignoredError.obc"
    for tool in (old,TOOL,FRESH,STRESS):
        assert ok(tool,"run",b,"main","--arg","거짓").decode().strip()=="성공(9)"
        r=execute(tool,"run",b,"main","--arg","참")
        assert r.returncode and b"E_ZERO_DIVIDE" in r.stderr and not r.stdout
    return dict(toolSha256=tools(),prior=digest(PRIOR),cases=results,fault=record)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=collect(Path(folder));save("demand",report)
        print("PASS",len(report["cases"]),"and a reachable arithmetic fault")
