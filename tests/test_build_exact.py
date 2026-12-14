"""Exact arithmetic must run on emitted RV64, with no Omnis or host service in Unicorn."""
import exact_release as rel
rel.setup()
from test_build_routes import (ROOT,OUT,TOOL,FRESH,STRESS,STAGE,FILES,ok,execute,tools,save,read,digest,
                               json,Path,tempfile,packed)
from test_rv64 import independent,segment,program,MAX,MIN,uc
from fractions import Fraction as F
from random import Random
from math import factorial
from hashlib import sha256
import operator,struct
import review_numbers

DEMO=ROOT/"tests/정확한수.omni"
REF=ROOT/"build/rv-exact-reference"
REFERENCE={"omnis-build.exe":"920ea91ef2eee3790365623d7cabb529fb4b8530e5a5d7424e2fdfc2e9754f53",
    "omnis-local-vm.dll":"f9e534c74e7dfe928d59c99bdd401afa38e65a9e2f62721f44e21dd2c68e3873",
    "omnis-generator-vm.dll":"081f216b0e64181c157b16d240c1e57cbc167a9a8cdc4cd3ea78a9cf835170ad",
    "generator.obc":"74404614229b474b3efd3a3cebcbf39ba8843f67aff28aec88e7f7fb9a26edbb",
    "contracts.obc":"2f8a8757e4b08ffa555e5a35eba61f717d226f1eb030ac664771550729c144d9"}
RESOURCE="E_RESOURCE";ZERO="E_ZERO_DIVIDE";DOMAIN="E_DOMAIN"
EXAMPLES={"주함수":"1/2","큰수":str(2**100),"소수합":"3/10","큰중간값":str(MAX),"나눔오류":ZERO,"큰분수":"7/6"}
SEED=6012913

def failed(code,exe,*args):
    v=execute(exe,*args)
    assert v.returncode==(3 if code==RESOURCE else 2) and not v.stdout and code.encode() in v.stderr,(code,args,v)
    return v.stderr.decode()

def match(expected,exe,*args):
    if expected.startswith("E_"):return failed(expected,exe,*args)
    actual=ok(exe,*args).decode().strip()
    assert actual==expected,(args,actual[:90],expected[:90])
    return ""

def probes():
    fast,debug=(ROOT/f"build/num-exact-{name}.exe" for name in ("fast","debug"))
    review_numbers.probes=[ROOT/"build/num-base.exe",fast,debug]
    return dict(**review_numbers.verify(),files={f.name:digest(f) for f in review_numbers.probes})

def loop(n):
    return f"""1 function inc
1-1 input x type:rational
1-2 output rational
1-3 return x+1/3

2 function main
2-1 output rational
2-2 var total type:rational value:(1/17)
2-3 loop mode:times count:{n}
2-3-1 set target:total value:inc(total)
2-4 return total+1/17
"""
def expressions():
    # Literal magnitudes, implicit integer-to-rational promotion and edge carries.
    yield from [("third","1/3",F(1,3)),("sum","1/3+1/6",F(1,2)),("decimal","0.1+0.2",F(3,10)),
        ("repeat","((1/3)*3)=1",True),("tiny","1.25e-31",F("1.25e-31")),("negative","-(0.75)",F(-3,4)),
        ("sign","(-1)/(-3)",F(1,3)),("cancel","(3/7)+(-3/7)",0),("power","2^100",2**100),
        ("inverse","(-2/3)^(-5)",F(-243,32)),("p0","(-2)^0",1),("zeroPositive","0^2",0),
        ("zeroPower","0^0",DOMAIN),("negativePower","0^(-2)",ZERO),("exponentLimit","1^100001",RESOURCE),
        ("noTruncation","(9223372036854775807+1)-1",MAX),("min",str(MIN),MIN),
        ("integer","(-9223372036854775808)/(-1)",2**63),("zero","17/0",ZERO),
        ("signedMod",f"({MIN})%(-1)",0),("negativeMod","(-17)%(-5)",-2),
        ("zeroMod","1%0",ZERO),("skip","false and (1/0=0)",False),("skipOr","true or (0^0=1)",True),
        ("evaluate","논리.모름 and (1/0=1)",ZERO),("literal0","0",0),("literal1","1",1),
        ("literalDecimal","0.123",F(123,1000)),("largeExponent","1^100000",1),
        ("deep","1/2+(2/3+(3/4+(4/5+(5/6+(6/7+(7/8))))))",sum(F(n,n+1) for n in range(1,8))),
        ("smaller","((2^200)+1)%(2^399)",2**200+1),("full","10^4095",10**4095),
        ("fullPlus","10^4095+1",10**4095+1),("maxDigits","(10^4095)*9",9*10**4095),
        ("over","10^4096",RESOURCE),("overAdd","(10^4095)*9+10^4095",RESOURCE),
        ("fullRem","(10^4095)%(10^4095-1)",1),("fullDiv","(10^4095)/(10^4095)",1),
        ("fullDen","1/(10^4095)",F(1,10**4095)),("smallProduct","123456789*987654321",123456789*987654321)]
    rng=Random(SEED)
    ops={"+":operator.add,"-":operator.sub,"*":operator.mul,"/":operator.truediv,
         "=":operator.eq,"!=":operator.ne,"<":operator.lt,">":operator.gt,">=":operator.ge,"<=":operator.le}
    for i in range(10):
        def ratio():
            bits=rng.choice([12,29,30,31,62,64,100,143])
            return F(rng.choice([-1,1])*(rng.getrandbits(bits)+1),rng.getrandbits(bits//2)+1)
        a=ratio();b=ratio() if i else a
        for k,(op,fn) in enumerate(ops.items()):
            yield f"ratio{i}_{k}",f"({a}) {op} ({b})",fn(a,b)
    for i in range(30):
        x=rng.choice((-1,1))*rng.getrandbits(512)
        y=rng.choice((-1,1))*(rng.getrandbits(rng.randrange(40,520))+1)
        yield f"rem{i}",f"({x}) % ({y})",x-int(F(x,y))*y
    for i in range(10):
        a=F(rng.randint(-80,80) or 1,rng.randint(1,41))
        b=rng.randint(-10,12)
        yield f"pow{i}",f"({a})^({b})",a**b
def extra_cases():
    yield "factorial","""1 function fact
1-1 input n type:integer
1-2 output integer
1-3 if n=0
1-3-1 then
1-3-1-1 return 1
1-3-2 else
1-3-2-1 return n * fact(n-1)
2 function main
2-1 output integer
2-2 return fact(60)
""",factorial(60)
    yield "forward","""1 function pass
1-1 input x type:rational
1-2 output rational
1-3 return x
2 function main
2-1 output rational
2-2 return pass(9223372036854775808)
""",2**63
    yield "alias","""1 function main
1-1 output rational
1-2 const initial value:((2^70)/13)
1-3 const copy value:initial
1-4 var c type:rational value:initial
1-5 loop mode:times count:2500
1-5-1 set target:c value:(c+1/13)
1-6 return copy + initial + c
""",F(3*2**70+2500,13)
    yield "nestedGC","""1 function shift
1-1 input x type:rational
1-2 output rational
1-3 var c type:rational value:x
1-4 loop mode:times count:2000
1-4-1 set target:c value:(c+1/3)
1-5 return c
2 function main
2-1 output rational
2-2 const q value:(1/9)
2-3 return q+(q+(q+(q+(q+shift(q)))))
""",6*F(1,9)+F(2000,3)
    for n in (0,1,100,10000):
        yield f"loop{n}",loop(n),2*F(1,17)+F(n,3)
    for n in ("-1","10^100"):
        yield ("negativeLoop" if n=="-1" else "earlyExit"),f"""1 function main
1-1 output integer
1-2 loop mode:times count:({n})
1-2-1 break
1-3 return 7
""",DOMAIN if n=="-1" else 7
    yield "poolOverflow",("1 function main\n1-1 output integer\n1-2 var n type:integer value:0\n"+
        "".join(f"1-{j+3} set target:n value:(n+{j})\n" for j in range(420))+
        "1-423 return n\n"),sum(range(420))

def verify(w,old,*,groups=None,compare=None):
    records={};before={}
    def run(tag,want,text=None,*,src=None,entry=(),flags=(),family="expression"):
        d=w/tag;d.mkdir()
        if not src:src=d/"program.omni";src.write_bytes(text.encode())
        elf=d/"code.elf";raw=d/"code.bin";image=d/"program.obc"
        if type(want) is bool:want="참" if want else "거짓"
        want=str(want)
        ok(TOOL,"build",src,image,*flags)
        match(want,TOOL,"run",image,*entry)
        result=json.loads(ok(TOOL,"build",src,elf,"--rv64",*entry,"--exact",*flags))
        assert result["target"]=="rv64-exact"
        if flags:ok(TOOL,"build",src,raw,"--rv64",*entry,"--exact",*flags)
        else:ok(FRESH,"build-rv64",src,raw,*entry,"--exact")
        code=segment(elf);assert raw.read_bytes()==code
        val,pc,ticks=independent(code)
        assert val==want,(tag,val[:120],want[:120])
        match(want,FRESH,"run-rv64",raw)
        record=dict(family=family,source=digest(src),expected=want,image=digest(image),
                    code=digest(raw),bytes=len(code),halt=pc,remaining=ticks)
        if want.startswith("E_"):
            diag=failed(want,TOOL,"verify-rv64",elf,src,*entry,"--exact","--stats",*flags)
            m=json.loads(ok(TOOL,"map-rv64",src,*entry,"--exact",*flags))
            assert m["sha256"]==digest(raw) and m["numeric"]=="exact" and m["arithmeticStart"]>pc
            f,=[f for f in m["functions"] if f["start"]<=pc<f["end"]]
            site=max((x for x in f["sites"] if x["pc"]<=pc),key=lambda x:x["pc"])
            assert hex(pc) in diag and "["+site["path"]+"]" in diag,(tag,diag,site)
            if "id" in site:assert site["id"] in diag
            record["site"]=site
        else:
            r=json.loads(ok(TOOL,"verify-rv64",elf,src,*entry,"--exact","--stats",*flags))
            assert r.pop("value")==want and r["instructions"]>0
            record.update(r)
        if tag in ("alias","nestedGC","loop10000"):assert record["bank_switches"]>=2
        if family in ("demo","program") or tag in ("full","fullPlus","maxDigits","over","overAdd","fullRem","fullDiv","fullDen"):
            test=d/"stress.bin";ok(STRESS,"build-rv64",src,test,*entry,"--exact")
            assert test.read_bytes()==code
            match(want,STRESS,"verify-rv64",test,src,*entry,"--exact")
            match(want,STRESS,"run",image,*entry)
        if tag in ("third","power","decimal","noTruncation","full","fullPlus","over","fullRem","fullDiv"):
            b=d/"before.elf"
            expected={"noTruncation":"E_RV_RANGE","power":"E_RV_OP"}.get(tag,"E_RV_TYPE")
            before[tag]=dict(legacy=expected)
            if tag=="noTruncation":
                # Re-run this as an integer so the old backend reaches the addition.
                q=d/"n.omni";q.write_bytes(program(f"({MAX}+1)-1").encode())
                ok(old,"build",q,b,"--rv64");failed(expected,old,"verify-rv64",b,q)
                ok(TOOL,"build",q,d/"after.bin","--rv64","--exact")
                match(str(MAX),TOOL,"verify-rv64",d/"after.bin",q,"--exact")
            else:failed(expected,old,"build",src,b,"--rv64")
            priorWant=RESOURCE if tag in ("full","fullPlus","over","fullRem","fullDiv") else want
            match(priorWant,old,"run",image)
            before[tag].update(vm=priorWant)
        if compare:
            compare(tag,d,src,entry,flags,record,code)
        records[tag]=record
    if not groups or "program" in groups:
        for tag,body,val in extra_cases():
            run(tag,val,body,family="program")
            print("program",tag,flush=True)
    if not groups or "demo" in groups:
        pkg=packed(w,"demo",DEMO.read_text(encoding="utf8"))
        for i,(entry,want) in enumerate(EXAMPLES.items()):
            for mode,p in (("text",DEMO),("packed",pkg)):
                run(f"{mode}{i}",want,src=p,entry=(entry,),family="demo")
            # Source work is charged in the initial s2 constant. Packing can
            # also reorder declarations. Each input must instead reproduce
            # its own bytes and the same independent result and operation count.
            a,b=records[f"text{i}"],records[f"packed{i}"]
            assert a["expected"]==b["expected"] and a.get("instructions")==b.get("instructions")
            assert a["bytes"]==b["bytes"]
            a["packedSameBytes"]=a["code"]==b["code"]
        lib=packed(w,"lib","1 function ratio module:M visibility:public\n1-1 input n type:integer\n1-2 output rational\n1-3 return (2^100)/n\n")
        lock=w/"calc.lock";ok(FRESH,"lock",lock,lib,"M","M")
        for n in (0,3):
            run(f"lib{n}",F(2**100,n) if n else ZERO,program(f"M::ratio({n})","rational"),
                flags=("--lock",lock,"--library",lib),family="linked")
    if not groups or "expression" in groups:
        for i,(tag,expr,val) in enumerate(expressions()):
            kind="logic" if tag=="evaluate" else "boolean" if type(val) is bool else "integer" if tag=="power" else "rational"
            run(tag,val,program(expr,kind))
            records[tag]["expression"]=expr
            if i%25==0:print(i,tag,flush=True)
    return records,before

def controls(w):
    # Raw DIVU and REMU semantics on zero; the language guards division separately.
    outputs={}
    for instr,want in [(0x02055533,"-1"),(0x02057533,"-17")]:
        raw=w/"control.bin"
        raw.write_bytes(struct.pack("<5I",0x44000113,0x00b11113,0xfef00513,instr,0x00100073))
        match(want,TOOL,"run-rv64",raw)
        assert independent(raw.read_bytes())[0]==want
        outputs[hex(instr)]=want
    # An untrusted file's reported pointer, sign, lengths and digits must all be bounded.
    for a in (0,-1,2047):
        raw.write_bytes(struct.pack("<3I",((a&4095)<<20)|0x513,0x00b00593,0x00100073))
        failed("E_RV_BOARD",TOOL,"run-rv64",raw)
    src=w/"small.omni";src.write_bytes(program("7").encode())
    one=w/"one.elf";two=w/"two.elf"
    ok(TOOL,"build",src,one,"--rv64");ok(TOOL,"build",src,two,"--rv64","--exact")
    failed("E_RV_MISMATCH",TOOL,"verify-rv64",one,src,"--exact")
    failed("E_RV_MISMATCH",TOOL,"verify-rv64",two,src)
    orig=digest(two);failed("E_IO",TOOL,"build",src,two,"--rv64","--exact")
    assert digest(two)==orig
    failed("E_ARGUMENT",TOOL,"build",src,w/"no.obc","--exact")
    failed("E_ARGUMENT",TOOL,"map-rv64",src,"--exact","--exact")
    assert not (w/"no.obc").exists()
    changed=bytearray(two.read_bytes());changed[-1]^=1
    test=w/"tamper.elf";test.write_bytes(changed)
    failed("E_RV_MISMATCH",TOOL,"verify-rv64",test,src,"--exact")
    # An exact frame does not accept packed values, and the old path stays available.
    q=w/"bad.omni";q.write_bytes(program("[1]","list<integer>").encode())
    failed("E_RV_TYPE",TOOL,"build",q,w/"no.bin","--rv64","--exact")
    assert not (w/"no.bin").exists()
    return dict(isa=outputs,invalidPointers=3,toolRejections=7)

def comparison(w,cases):
    exe=REF/FILES[0]
    assert {n:digest(REF/n) for n in FILES}==REFERENCE
    rows={}
    for tag in ("loop0","loop1","loop100","loop10000","third","sum","power","noTruncation","decimal"):
        p=w/tag/"program.omni";target=w/tag/"ref.elf"
        ok(exe,"build",p,target,"--rv64","--exact")
        a=json.loads(ok(exe,"verify-rv64",target,p,"--exact","--stats"))
        code=segment(target)
        assert independent(code)[0]==a["value"]==cases[tag]["expected"]
        rows[tag]=dict(before=dict(bytes=len(code),sha256=sha256(code).hexdigest(),instructions=a["instructions"]),
                       after={k:cases[tag][k] for k in ("bytes","instructions","code")})
    assert rows["loop10000"]["after"]["instructions"]<rows["loop10000"]["before"]["instructions"]
    return rows

def collect(w):
    old=rel.previous(w)
    cases,before=verify(w,old)
    return dict(toolSha256=tools(),fresh=digest(FRESH),stress=digest(STRESS),prior=digest(rel.PRIOR),
                reference=REFERENCE,unicorn=uc.__version__,seed=SEED,probes=probes(),cases=cases,
                previous=before,controls=controls(w),comparison=comparison(w,cases))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=collect(Path(folder))
        save("exact",result)
        print("PASS",len(result["cases"]),result["probes"])
