"""Specialization of repeated reads, compared with every concrete input in the small cases."""
import reread_release as rel
from reread_release import FRESH,STRESS,PRIOR,OUT
from test_build_logic import (ROOT,STAGE,TOOL,EXE,FILES,ok,execute,tools,read,save,digest,Path,json,tempfile,
                              simple,start,walk,BAD,entry,packed,parsed,combine,check_one,labels,branch,VALUES,TABLES)
from itertools import product

RULE=ROOT/"src/bootstrap/bind/입력추적.omni"

def main_fn(types,body):
    options="".join(f"3-{k} input {name} type:{t}\n" for k,(name,t) in enumerate(types.items(),1))
    size=len(types)+1
    return BAD+"3 function main\n"+options+f"3-{size} output {simple}\n"+"".join(f"3-{k} {row}\n" for k,row in enumerate(body,size+1))

def single(expr,arm=1,typ="boolean"):
    return main_fn({"flag":typ},[start,branch(expr,arm,typ=="logic","3-4")])

def negate(n):return (1,0,2)[n]
def table(op,a,b):return int(TABLES[op][a*3+b])

def cases():
    for typ,bound in (("boolean",2),("logic",3)):
        for op,token in (("and","그리고"),("or","or"),("=","="),("!=","!=")):
            for invert in (False,True):
                rhs="(아님 flag)" if invert else "flag"
                for arm in range(bound):
                    src=single("flag "+token+" "+rhs,arm,typ)
                    result=[table(op,x,negate(x) if invert else x) for x in range(bound)]
                    tag=f"{typ}{list(TABLES).index(op)}{'Not' if invert else 'Same'}{arm}"
                    yield tag,src,[(x,) for x in range(bound)],result,arm
    for typ,bound in (("boolean",2),("logic",3)):
        args=list(product(range(bound),repeat=2))
        for j,(text,fn) in enumerate([
                ("x0 = x1",lambda a,b:table("=",a,b)),
                ("(x0 and x1) or ((not x0) and x1)",lambda a,b:table("or",table("and",a,b),table("and",negate(a),b))),
                ("(x0 = x1) and (x0 != x1)",lambda a,b:table("and",table("=",a,b),table("!=",a,b))),
                ("(x0 or (not x0)) and (x1 or (not x1))",lambda a,b:table("and",table("or",a,negate(a)),table("or",b,negate(b))))]):
            for arm in range(bound):
                src=main_fn({"x0":typ,"x1":typ},[start,branch(text,arm,typ=="logic","3-5")])
                yield f"both{typ}{j}-{arm}",src,args,[fn(*v) for v in args],arm

def transitions():
    args=[(0,),(1,)]
    boolean={"flag":"boolean"}
    def code(prefix,text):
        return main_fn(boolean,[start,*prefix,branch(text,1,False,"3-"+str(4+len(prefix)))])
    yield "copied",code(["const copy value:flag"],"copy = flag"),args,[1,1],1
    yield "inverted",code(["const copy value:not flag"],"copy = flag"),args,[0,0],1
    yield "afterWrite",code(["var work type:boolean value:flag","const old value:work",
       "set target:work value:not work"],"old != work"),args,[1,1],1
    yield "afterReset",code(["var work type:boolean value:flag","const old value:work",
       "set target:work value:true"],"old = work"),args,[0,1],1
    for n in (1,2,3,127,128):
        first=["var work type:boolean value:flag",f"loop mode:times count:{n}\n3-5-1 set target:work value:not work"]
        yield f"toggle{n}",code(first,"work = flag"),args,[1-n%2]*2,1
        second=["var work type:boolean value:false",f"loop mode:times count:{n}\n3-5-1 set target:work value:flag"]
        yield f"transfer{n}",code(second,"work = flag"),args,[1,1],1
    helper="4 function flip\n4-1 input bit type:boolean\n4-2 output boolean\n4-3 return not bit\n"
    yield "twoFrames",code(["const other value:flip(bit:flag)"],"flip(bit:other) = flag")+helper,args,[1,1],1
    yield "returnPath",code(["const other value:flip(bit:flag)"],"other = flag")+helper,args,[0,0],1
    yield "beforeStart",main_fn(boolean,["const other value:not flag",start,
            branch("other != flag",1,False,"3-5")]),args,[1,1],1
    yield "deadRight",code([],"(flag or (not flag)) or ((1%0)=0)"),args,[1,1],1
    yield "liveLoop",code(["var result0 type:boolean value:false",
          "loop mode:times count:2\n3-5-1 set target:result0 value:(result0 != flag)"],"result0"),args,[0,0],1
    yield "branchRead",code(["var answer type:boolean value:true",
           "조건 값:flag\n3-5-1 참일때\n3-5-1-1 set target:answer value:flag\n3-5-2 거짓일때"],"answer"),args,[1,1],1
    yield "onlyOnce",code([],"flag"),args,[0,1],1

def actual(b,old,flow,args):
    flags=[s for value in args for s in ("--arg",VALUES[value])]
    logargs=["audit-tasks",b,"--events","--responsibility","main",*flags]
    raw=ok(TOOL,*logargs)
    assert raw==ok(old,*logargs)==ok(FRESH,*logargs)
    log=parsed(raw,b);combined=combine(log,flow)
    return dict(inputs=list(args),digest=log.digest,answer=log.end["value"],reads=[x["readTickets"] for x in combined])

def concrete(w,old,group):
    out={}
    for tag,src,args,answers,arm in group:
        seen=[int(x==arm) for x in answers]
        want="wait" if all(seen) else "mixed" if any(seen) else "drop"
        p=packed(w,tag,src);r=check_one(w,p,tag,old,[want],run=False)
        f=r["flow"]
        assert f["scanComplete"] and not f.get("mergedReads"),tag
        rows=[actual(w/(tag+".obc"),old,f,x) for x in args]
        assert [x["answer"] for x in rows]==[f"성공({10+i})" for i in answers],tag
        assert [x["reads"] for x in rows]==[[v] for v in seen],tag
        if tag=="onlyOnce":assert "truthSplits" not in f
        if tag in ("boolean0Not1","boolean1Not1","logic2Same0","logic3Same1"):
            assert f["truthSplits"]==1 and labels(r["before"])==["mixed"]
        r["runs"]=rows
        out[tag]=r
    return out

def saturated(n):
    opts={f"b{i}":"boolean" for i in range(n)}
    copies=[f"const c{i} value:b{i}" for i in range(n)]
    comparisons=[f"const same{i} value:c{i} = b{i}" for i in range(n)]
    return main_fn(opts,[start,*copies,*comparisons,branch(f"b0 = b{n-1}",1,False,f"3-{n*3+3}")])

def mutations(w,old):
    base=(STAGE/"contracts.omni").read_text(encoding="utf8")
    folder=w/"fault";folder.mkdir()
    for f in FILES:
        if f!="contracts.obc":(folder/f).write_bytes((STAGE/f).read_bytes())
    exe=folder/FILES[0]
    p=packed(w,"check",single("flag and (not flag)"))
    b=w/"normal.obc";ok(TOOL,"build",p,b)
    saved=w/"saved.obc";saved.write_bytes(b.read_bytes())
    expected=json.loads(ok(TOOL,"check-tasks",b))
    # A checker explicitly supplied from the last release can use the seed fallback.
    z=w/"legacy.obc"
    assert json.loads(ok(TOOL,"build",p,z,"--checker",old.parent/"contracts.obc","--review-tasks"))["taskFlow"]==expected
    assert digest(b)==digest(z)
    result={}
    for name,old_word,new in [("empty","empty","known"),("last","last","split"),("known","known","last"),
                           ("split","split","merged"),("merged","merged","split"),("invalid","last","invalid_action")]:
        fragment=next(line for line in base.splitlines() if line.startswith("648-") and line.endswith('"'+old_word+'"'))
        code=base.replace(fragment,fragment.replace('"'+old_word+'"','"'+new+'"'))
        spec=w/f"{name}.omni";spec.write_bytes(code.encode())
        image=w/f"{name}.obc";ok(FRESH,"build",spec,image)
        (folder/"contracts.obc").write_bytes(image.read_bytes())
        for args in (["check-tasks",b],["build",p,saved,"--review-tasks"]):
            r=execute(exe,*args)
            assert r.returncode and b"E_BIND_PROFILE" in r.stderr and not r.stdout and digest(saved)==digest(b),(name,r.stderr)
        result[name]=digest(image)
    return result




def collect(w):
    rel.setup();old=rel.previous(w)
    groups={}
    for title,fn in (("matrix",cases),("transitions",transitions)):
        d=w/title;d.mkdir()
        rows=groups[title]=concrete(d,old,fn())
        print("PASS",title,len(rows),sum(len(x["runs"]) for x in rows.values()),flush=True)
    stress={}
    for n in (3,7,9):
        tag=f"wide{n}"
        p=packed(w,tag,saturated(n))
        r=check_one(w,p,tag,old,["mixed"],run=False)
        f=r["flow"]
        assert f["scanComplete"] and f["truthSplits"]==min(2**n-1,64)
        assert (f.get("mergedReads",0)>0)==(n>=7)
        rows=[actual(w/(tag+".obc"),old,f,seq) for seq in [(0,)*n,(1,)*n,(1,)+(0,)*(n-1),(0,)+(1,)*(n-1)]]
        assert [v["reads"] for v in rows]==[[1],[1],[0],[0]]
        stress[tag]={**r,"runs":rows}
    groups["stress"]=stress
    # Check reasoning inside a guard when the right operand truly fails.
    tag="divide";code=single("(flag and (not flag)) or ((1%0)=1)")
    p=packed(w,tag,code)
    r=check_one(w,p,tag,old,["review"],run=False)
    assert not r["flow"]["scanComplete"] and r["flow"]["sites"][0]["reason"]=="zero-divisor"
    for tool in (old,TOOL,FRESH,STRESS):
        for v in ("true","false"):
            result=execute(tool,"run",w/(tag+".obc"),"main","--arg",v)
            assert result.returncode and b"E_ZERO_DIVIDE" in result.stderr
    groups["fault"]={tag:r}
    return dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                groups=groups,rule=digest(RULE),mutations=mutations(w,old))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=collect(Path(folder));save("reread",result)
        print("PASS",len(result["mutations"]),"checker faults")
