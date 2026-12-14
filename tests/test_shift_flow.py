"""Proof by replay for the accepted paths, counterexamples outside them."""
from test_shift_contract import *

def paired(n):
    a,b=5,-7
    for _ in range(n):a,b=b+3,a-1
    src=BAD+entry(simple,[start,"var a type:integer value:5","var b type:integer value:-7",
        f"loop mode:times count:{n}\n3-5-1 const tmp value:a\n3-5-2 set target:a value:3+b\n3-5-3 set target:b value:tmp-1",
        f"조건 값:(a = {a})\n3-6-1 참일때\n3-6-1-1 조건 값:(b = {b})\n3-6-1-1-1 참일때\n3-6-1-1-1-1 "+
        walk("x","3-6-1-1-1-1")+"\n3-6-1-1-2 거짓일때\n3-6-2 거짓일때",
        "return ok(a-b)"])
    return src,a-b

def groups():
    for tag,initial,calc,total,test,read in [
        ("sum",0,"total + 1",16384,"= 16384",1),("lower",0,"total + 1",16384,"< 16384",0),
        ("sub",-10,"total - 1",-16394,"<= -16394",1),("left",9,"2 + total",32777,"!= 32777",0),
        ("negative",7,"total + (-2)",-32761,"> -32762",1),("cancel",5,"total + 2 - 2",5,">= 6",0),
        ("reset",4,"(9 - 11) + 3",1,"= 1",1),("minus",2,"total - (-2)",32770,"!= 1",1),
        ("limit",0,"total + 35184372088832",2**59,"= 576460752303423488",1)]:
        yield tag,addcase(initial=initial,calc=calc,test="total "+test),total,read,128**2
    for n in (0,1,2,3,7,15,31,32,64,65,127,128):
        code,expected=paired(n)
        yield "pair"+str(n),code,expected,1,n if n>1 else 0

def budgets():
    for tag,initial,calc,expected in [
        ("below",127,"total - 1","refused"),("zeroBudget",128,"total - 1","drop"),
        ("upper",4294967167,"total + 1","drop"),("above",4294967168,"total + 1","refused"),
        ("wide",2**61-2,"total + 1","review"),("huge",10**34,"total - 1","review")]:
        code=BAD+entry(simple,[f"var total type:integer value:{initial}","loop mode:times count:128\n3-3-1 set target:total value:"+calc,
                  start.replace("bad())","bad(),total)"),"return ok(1)"])
        yield tag,code,expected

def collect_flow(w):
    rel.setup();old=rel.previous(w)
    rows={}
    def run(tag,src,want=None,actual=True):
        d=w/tag;d.mkdir()
        r=check_one(d,packed(d,tag,src),tag,old,want,run=actual)
        rows[tag]=r
        return r
    for tag,src,total,seen,rounds in groups():
        r=run(tag,src,["wait" if seen else "drop"])
        assert r["flow"].get("integerRounds",0)==rounds and r["flow"]["scanComplete"],tag
        assert r["value"]==f"성공({total})" and r["actual"][0]["readTickets"]==seen,tag
        if tag in ("sum","lower","sub"):assert labels(r["before"])==["review"]
    for tag,src,expected in budgets():
        r=run(tag,src,[expected])
        assert not r["flow"].get("integerRounds") if expected=="review" else r["flow"]["integerRounds"]==128
        if expected=="drop":assert r["actual"][0]["admitted"]==1
        else:assert r["value"]=="실패(잘못된예산)" and not r["rejected"]
    for tag,expr,reason,err in [
        ("mod","const tmp value:9%0","zero-divisor","E_ZERO_DIVIDE"),
        ("count","loop mode:times count:(1-2)\n3-3-1 const tmp value:1","negative-count","E_DOMAIN")]:
        r=run(tag,BAD+entry(simple,[start,expr,"return ok(1)"]),["review"],False)
        assert r["flow"]["sites"][0]["reason"]==reason and not r["rejected"]
        for tool in (old,TOOL,FRESH,STRESS):
            fault=execute(tool,"run",w/tag/(tag+".obc"))
            assert fault.returncode and err.encode() in fault.stderr
        r["fault"]=err
    for tag,src in [("large",addcase(n=129)),("wideLiteral",addcase(calc="total+35184372088833")),
         ("mul",addcase(initial=1,calc="total*1")),("twoInputs",addcase(calc="total+total")),
         ("reverse",addcase(calc="1-total"))]:
        r=run(tag,src,["review"])
        assert not r["flow"].get("integerRounds") and not r["rejected"]
    return dict(toolSha256=tools(),prior=digest(PRIOR),programs=rows)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        value=collect_flow(Path(folder));save("shift-flow",value)
        print("PASS",len(value["programs"]),"computations")
