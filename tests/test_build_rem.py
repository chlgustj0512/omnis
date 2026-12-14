"""Native REM differential test. Signed quotient uses integer division of magnitudes only."""
import rem_release as rel
rel.setup()
from test_build_demand import (ROOT,TOOL,STAGE,FRESH,STRESS,OUT,ok,execute,tools,save,read,digest,
    json,Path,tempfile,packed,main_fn,branch,start,labels,actual,check_one)
from test_rv64 import independent,segment,program,MIN,MAX,uc
from rv_remainder_baseline import PROBES
from itertools import product
from random import Random
import struct

DEMO=ROOT/"examples/rv64/나머지.omni"
ZERO="E_ZERO_DIVIDE"
# bne t1,zero,+12 ; addi a1,zero,10 ; ebreak ; rem t2,t0,t1
CHECK=bytes.fromhex("63160300 9305a000 73001000 b3e36202")

def reject(code,tool,*args):
    r=execute(tool,*args)
    assert r.returncode==2 and not r.stdout and code.encode() in r.stderr,(args,r)
    return r.stderr.decode()

def result(expected,tool,*args):
    if expected==ZERO:return reject(ZERO,tool,*args)
    assert ok(tool,*args).decode().strip()==expected,(args,expected)
    return ""

def answer(a,b):
    if not b:return ZERO
    q=abs(a)//abs(b)
    if (a<0)!=(b<0):q=-q
    return str(a-b*q)

def native(w,old):
    records={}
    def compare(name,expr,want,kind="integer",*,text=None,entry=(),source=None,flags=()):
        folder=w/name;folder.mkdir()
        src=source or folder/(name+".omni")
        if not source:src.write_bytes((text or program(expr,kind)).encode())
        b=folder/"main.obc";e=folder/"code.elf";raw=folder/"code.bin"
        ok(TOOL,"build",src,b,*flags)
        result(want,TOOL,"run",b,*entry)
        ok(TOOL,"build",src,e,"--rv64",*entry,*flags)
        machine=segment(e)
        assert CHECK in machine,name
        if flags:ok(TOOL,"build",src,raw,"--rv64",*entry,*flags)
        else:ok(FRESH,"build-rv64",src,raw,*entry)
        assert machine==raw.read_bytes()
        value,pc,fuel=independent(machine)
        assert value==want,(name,value,want)
        diag=result(want,TOOL,"verify-rv64",e,src,*entry,*flags)
        result(want,FRESH,"run-rv64",raw)
        m=json.loads(ok(TOOL,"map-rv64",src,*entry,*flags))
        assert m["sha256"]==digest(raw) and m["bytes"]==len(machine)
        stats={}
        if diag:
            function,=[f for f in m["functions"] if f["start"]<=pc<f["end"]]
            site=max((x for x in function["sites"] if x["pc"]<=pc),key=lambda x:x["pc"])
            assert hex(pc) in diag and "["+site["path"]+"]" in diag,(diag,site)
            if "id" in site:assert site["id"] in diag
            stats["fault"]=site
        else:
            stats=json.loads(ok(TOOL,"verify-rv64",raw,src,*entry,*flags,"--stats"))
            assert stats["value"]==want and stats["instructions"]>0
        records[name]=dict(expression=expr,want=want,image=digest(b),code=digest(raw),bytes=len(machine),
             pc=pc,remaining=fuel,**stats)
        return src,e,raw
    before=rel.prior("remainder-baseline")["cases"]
    for name,expr,want in PROBES:
        p,e,raw=compare(name,expr,want)
        z=w/name/"ref.elf"
        reject("E_RV_OP",old,"build",p,z,"--rv64")
        assert not z.exists() and before[name]==dict(expr=expr,vm=want,native="E_RV_OP",image=records[name]["image"])
        result(want,old,"run",e.with_name("main.obc"))
        ok(STRESS,"build-rv64",p,z)
        assert z.read_bytes()==e.read_bytes()
        result(want,STRESS,"verify-rv64",z,p)
    print("PASS frozen VM/board gap and direction of remainder",flush=True)
    numbers=(MIN,MIN+1,-5,-1,0,1,5,MAX-1,MAX)
    rng=Random(681421)
    pairs=[*product(numbers,repeat=2),*((rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(48))]
    for i,(a,b) in enumerate(pairs):compare(f"pair{i}",f"({a}) % ({b})",answer(a,b))
    compare("skipAnd","false and ((17%0)=1)","거짓","boolean")
    compare("skipOr","true or ((17%0)=1)","참","boolean")
    compare("unknown","논리.모름 and ((17%0)=1)",ZERO,"logic")
    compare("spill","(81 % (21 % (19 % (13 % (7 % 4)))))",ZERO)
    compare("loop",None,"-2",text="""1 function main
1-1 output integer
1-2 var x type:integer value:-17
1-3 loop mode:times count:50
1-3-1 set target:x value:(x % 5)
1-4 return x
""")
    doc=packed(w,"sample",DEMO.read_text(encoding="utf8"))
    for i,(entry,want) in enumerate((("주함수","21"),("음수","-2"),("최솟값","0"),("잘못된계산",ZERO))):
        compare(f"gcd{i}",None,want,entry=(entry,),source=doc)
    lib=packed(w,"library","1 function rem module:M visibility:public\n1-1 input d type:integer\n1-2 output integer\n1-3 return (-17)%d\n")
    lock=w/"calc.lock";ok(FRESH,"lock",lock,lib,"M","A")
    flags=("--lock",lock,"--library",lib)
    for n in (5,0):compare(f"library{n}",f"A::rem({n})",answer(-17,n),flags=flags)
    # Direct ISA control: initialize sp, a0=-17, execute REM with zero divisor and halt.
    bare=w/"direct.bin"
    bare.write_bytes(struct.pack("<5I",0x44000113,0x00b11113,0xfef00513,0x02056533,0x00100073))
    result("-17",FRESH,"run-rv64",bare)
    assert independent(bare.read_bytes())[0]=="-17"
    src=w/"positive/positive.omni";exe=w/"positive/code.elf"
    saved=digest(exe)
    reject("E_IO",TOOL,"build",src,exe,"--rv64")
    assert digest(exe)==saved
    for offset,code in ((20,"E_RV_FILE"),(-1,"E_RV_MISMATCH")):
        bad=w/"mutated.elf";data=bytearray(exe.read_bytes());data[offset]^=1;bad.write_bytes(data)
        reject(code,TOOL,"verify-rv64",bad,src)
    reject("E_RV_MISMATCH",TOOL,"verify-rv64",exe,w/"negative/negative.omni")
    reject("E_RV_MISMATCH",TOOL,"verify-rv64",w/"gcd0/code.elf",doc,"음수")
    for args in [("map-rv64",src,"--stats"),("verify-rv64",exe,src,"--stats","--stats"),
                 ("verify-rv64",exe,src,"--review-tasks"),("map-rv64",src,"--library",lib)]:
        reject("E_ARGUMENT",TOOL,*args)
    q=w/"wide.omni";q.write_bytes(program(f"{MAX+1} % 3").encode())
    ok(TOOL,"build",q,w/"wide.obc");result("2",TOOL,"run",w/"wide.obc")
    reject("E_RV_RANGE",TOOL,"build",q,w/"wide.bin","--rv64")
    assert not (w/"wide.bin").exists()
    q.write_bytes(program(f"({MAX} + 1) % 3").encode())
    ok(TOOL,"build",q,w/"overflow.bin","--rv64")
    reject("E_RV_RANGE",TOOL,"verify-rv64",w/"overflow.bin",q)
    assert independent((w/"overflow.bin").read_bytes())[0]=="E_RV_RANGE"
    return dict(cases=records,unicorn=uc.__version__,directZero="-17",oldRejected=len(PROBES),
                pairs=len(pairs),zero=sum(x["want"]==ZERO for x in records.values()))

def tickets(w,old):
    records={}
    for i,(expr,wait) in enumerate([("17 % 5 = 2",True),("-17 % 5 = 2",False),
             ("(-17) % (-5) = -2",True),("17 % (-5) = -2",False),
             ("(17 % 5) % 2 = 0",True),("17 % 0 = 0",None)]):
        tag="ticket"+str(i)
        p=packed(w,tag,main_fn({},[start,branch(expr,1,False,"3-3")]))
        r=check_one(w,p,tag,old,["review" if wait is None else "wait" if wait else "drop"],run=False)
        b=w/(tag+".obc")
        if wait is None:
            assert labels(r["before"])==["review"] and r["flow"]["sites"][0]["reason"]=="zero-divisor"
            for exe in (TOOL,old,FRESH,STRESS):reject(ZERO,exe,"run",b)
        else:
            assert labels(r["before"])==["mixed"]
            r["capture"]=actual(b,old,r["flow"],())
            assert r["capture"]["reads"]==[int(wait)]
        records[expr]=r
    return records

def collect(w):
    old=rel.previous(w)
    return dict(toolSha256=tools(),prior=digest(rel.PRIOR),fresh=digest(FRESH),stress=digest(STRESS),
                tickets=tickets(w,old),**native(w,old))
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        item=collect(Path(folder));save("remainder",item)
        print("PASS",len(item["cases"]),item["zero"],len(item["tickets"]))
