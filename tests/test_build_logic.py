"""Compare three-valued conditions to literal tables and executed guest branches."""
import logic_release as rel
from logic_release import FRESH,STRESS,OUT,PRIOR
from test_build_routes import (ROOT,STAGE,TOOL,EXE,FILES,ok,execute,digest,tools,read,save,Path,json,tempfile,
                              simple,start,walk,BAD,entry,packed,parsed,combine,check_one)
from test_build_isolation import labels

RULE=ROOT/"src/bootstrap/bind/조건판정.omni"
# Index order is false, true, unknown. These tables do not call compiler code.
TABLES={"and":"000012022","or":"012111212","=":"102012222","!=":"012102222"}
VALUES=("거짓","참","논리.모름")
ARMS=("거짓일때","참일때","모름일때")

def branch(text,arm,logic=True,location="3-5"):
    cond=f"조건 값:({text})"
    for j,name in enumerate(ARMS[:3 if logic else 2]):
        at=location+"-"+str(j+1)
        cond+=f"\n{at} {name}"
        if j==arm:cond+=f"\n{at}-1 "+walk("x",at+"-1")
        cond+=f"\n{at}-{2 if j==arm else 1} return ok({10+j})"
    return cond

def program(text,arm,a=0,b=1):
    return BAD+entry(simple,[start,f"var a type:logic value:{VALUES[a]}",f"var b type:logic value:{VALUES[b]}",branch(text,arm)])

def numeric(text,arm=1):
    return BAD+entry(simple,[start,"const a value:3","const b value:4",branch(text,arm,False)])

def matrix():
    for name,table in TABLES.items():
        for j,token in enumerate(table):
            op={"and":"그리고","or":"또는"}.get(name,name) if j%2 else name
            a,b=divmod(j,3)
            answer=int(token)
            for arm in (answer,(answer+1)%3):
                yield f"logic{list(TABLES).index(name)}-{a}-{b}-{arm}",program(f"a {op} b",arm,a,b),answer,arm
    for j,token in enumerate("102"):
        for arm in (int(token),(int(token)+1)%3):
            yield f"neg{j}-{arm}",program("아님 a",arm,j),int(token),arm
    for tag,expr,ans in (("andYes","(a=3) and (b=4)",1),("andNo","(a=3) 그리고 (b=3)",0),
        ("orYes","(a=0) 또는 (b=4)",1),("orNo","(a=0) or (b=3)",0),
        ("chain","((a=3) and (b=4)) or ((b%0)=1)",1),
        ("skipAll","((a=3) and (b=3)) and ((b%0)=1)",0),
        ("skipRhs","(a!=3) and ((b%0)=1)",0),("skipOr","(a=3) or ((b%0)=1)",1),
        ("equalBools","((a=3)=(b=4))",1),("diffBools","((a=3)!=(b=4))",0)):
        yield tag,numeric(expr),ans,1
    for tag,expr,a,b,ans in (("notUnknown","not (a or b)",2,0,2),
                ("mixedAnd","a and (3=4)",2,0,0),("mixedOr","(3!=4) or b",0,2,1),
                ("same","(a=a) and (b!=b)",2,2,2),("nestedLogic","(a and b) or (not b)",1,2,2),
                ("lateGuard","(a and b) and ((4%0)=1)",2,0,0)):
        yield tag,program(expr,ans,a,b),ans,ans

def fault_cases():
    return {"needAnd":numeric("(a=3) and ((b%0)=1)"),"needOr":numeric("(a!=3) or ((b%0)=1)"),
            "needLeft":numeric("((b%0)=1) or (a=3)"),
            "unknownAnd":program("a and ((4%0)=1)",1,2),"unknownOr":program("a or ((4%0)=1)",1,2)}

def effects():
    consume="""4 function consume
4-1 input h type:task<integer,text>
4-2 output boolean
4-3 대조 값:task.wait(h)
4-3-1 경우 패턴:성공(v)
4-3-1-1 return false
4-3-2 경우 패턴:실패(e)
4-3-2-1 return true
"""
    produce="""4 function produce
4-1 output boolean
4-2 대조 값:task.start(bad())
4-2-1 경우 패턴:성공(h)
4-2-1-1 return true
4-2-2 경우 패턴:실패(e)
4-2-2-1 return false
"""
    for op in ("and","or"):
        for a in range(3):
            use=(op,a) not in (("and",0),("or",1))
            expect=int(TABLES[op][a*3+1])
            for kind,helper in (("consume",consume),("produce",produce)):
                right="consume(h:x)" if kind=="consume" else "produce()"
                body=[start if kind=="consume" else "const initial value:0",
                      f"var a type:logic value:{VALUES[a]}","const b value:4",branch("a "+op+" "+right,-1)]
                code=BAD+entry(simple,body)+helper
                want=(["wait" if use else "drop"] if kind=="consume" else ["drop"] if use else [])
                yield f"{kind}-{op}-{a}",code,want,expect

def open_inputs():
    # No value for flag is known. Compare every branch to the set of all
    # possible outputs. In particular, "unknown" is not every possible output.
    for idx,(typ,expr,answers) in enumerate([
        ("logic","flag and 거짓",{0}),("logic","flag or 참",{1}),("logic","flag and 논리.모름",{0,2}),
        ("logic","flag or 논리.모름",{1,2}),("logic","flag = 논리.모름",{2}),
        ("logic","not (flag and 논리.모름)",{1,2}),("logic","(flag and 논리.모름) 또는 참",{1}),
        ("boolean","flag and 논리.모름",{0,2}),("boolean","flag or 논리.모름",{1,2}),
        ("boolean","(flag and 참) = 논리.모름",{2})]):
        for arm in range(3):
            code=BAD+f"3 function main\n3-1 input flag type:{typ}\n3-2 output {simple}\n3-3 {start}\n3-4 "+branch(expr,arm,True,"3-4")+"\n"
            want="drop" if arm not in answers else "wait" if len(answers)==1 else "mixed"
            yield f"input{idx}-{arm}",code,want

def mutations(w,old):
    base=(STAGE/"contracts.omni").read_text(encoding="utf8")
    folder=w/"fault";folder.mkdir()
    for f in FILES:
        if f!="contracts.obc":(folder/f).write_bytes((STAGE/f).read_bytes())
    exe=folder/FILES[0]
    p=packed(w,"check",numeric("(a=3) and (b=4)"))
    b=w/"normal.obc";ok(TOOL,"build",p,b)
    saved=w/"saved.obc";saved.write_bytes(b.read_bytes())
    expected=json.loads(ok(TOOL,"check-tasks",b))
    # A checker explicitly supplied from the last release can use the seed fallback.
    z=w/"legacy.obc"
    assert json.loads(ok(TOOL,"build",p,z,"--checker",old.parent/"contracts.obc","--review-tasks"))["taskFlow"]==expected
    assert digest(b)==digest(z)
    result={}
    expressions=["left 그리고 right","left 또는 right","left = right","left != right","아님 left"]
    key="647-4 반환 ["+", ".join(expressions)+"]"
    assert base.count(key)==1
    for j in range(7):
        name=f"tamper{j}"
        row=expressions.copy()
        if j<5:row[j]="논리.모름"
        elif j==5:row.pop()
        else:row.append("left")
        code=base.replace(key,"647-4 반환 ["+", ".join(row)+"]")
        spec=w/f"{name}.omni";spec.write_bytes(code.encode())
        image=w/f"{name}.obc";ok(FRESH,"build",spec,image)
        (folder/"contracts.obc").write_bytes(image.read_bytes())
        for args in (["check-tasks",b],["build",p,saved,"--review-tasks"]):
            r=execute(exe,*args)
            assert r.returncode and b"E_BIND_PROFILE" in r.stderr and not r.stdout and digest(saved)==digest(b),(name,r.stderr)
        result[name]=digest(image)
    return result



def summarize(w):
    rel.setup()
    old=rel.previous(w);groups={}
    def run(group,name,code,want,execute_guest=True):
        p=packed(w,name,code)
        data=check_one(w,p,name,old,want,run=execute_guest)
        groups.setdefault(group,{})[name]=data
        return data
    for name,code,expected,arm in matrix():
        r=run("closed",name,code,["wait" if expected==arm else "drop"])
        assert r["value"]==f"성공({10+expected})" and r["actual"][0]["readTickets"]==int(expected==arm),name
        assert r["flow"]["scanComplete"]
        if name in ("andNo","andYes","orNo","orYes"):
            assert labels(r["before"])==["mixed"]
    print("PASS closed",len(groups["closed"]),flush=True)
    for name,code,want,outcome in effects():
        r=run("effects",name,code,want)
        assert r["value"]==f"성공({10+outcome})",name
        assert sum(x["admitted"] for x in r["actual"])==len(want)
        assert sum(x["readTickets"] for x in r["actual"])==want.count("wait")
    for name,code in fault_cases().items():
        r=run("faults",name,code,["review"],False)
        assert not r["rejected"] and r["flow"]["sites"][0]["reason"]=="zero-divisor"
        for exe in (old,TOOL,FRESH,STRESS):
            err=execute(exe,"run",w/(name+".obc"))
            assert err.returncode and b"E_ZERO_DIVIDE" in err.stderr
        r["fault"]="E_ZERO_DIVIDE"
    for name,code,want in open_inputs():
        r=run("open",name,code,[want],False)
        assert r["flow"]["scanComplete"]
    # Recreate the original observation that an inline compound condition
    # was less precise than two nested tests in a loop after slot swaps.
    from test_shift_flow import paired
    import re
    for n in (0,1,2,3,32,65,127,128):
        src,value=paired(n)
        a,b=re.findall(r"\(([ab] = -?\d+)\)",src)
        text=src.split("3-6 조건")[0]+f"3-6 조건 값:(({a}) and ({b}))\n3-6-1 참일때\n3-6-1-1 "+walk("x","3-6-1-1")+"\n3-6-2 거짓일때\n3-7 return ok(a-b)\n"
        r=run("pairs","pairBoth"+str(n),text,["wait"])
        ref=rel.prior("shift-flow")["programs"]["pair"+str(n)]
        assert labels(r["before"])==["mixed"] and r["value"]==ref["value"]==f"성공({value})"
        assert r["actual"][0]["readTickets"]==ref["actual"][0]["readTickets"]==1
    for k,rs in groups.items():print(k,len(rs),sum(labels(r["flow"])!=labels(r["before"]) for r in rs.values()),flush=True)
    return dict(toolSha256=tools(),prior=digest(PRIOR),fresh=digest(FRESH),stress=digest(STRESS),rule=digest(RULE),
                groups=groups,mutations=mutations(w,old))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data=summarize(Path(folder));save("logic",data)
        print("PASS",len(data["mutations"]),"malformed condition tables")
