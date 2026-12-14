"""Compile explicit UTF-8 byte access, pure Omnis number parsing and exact streaming aggregation."""
from check_number_history import (ROOT,OUT,PRE,STAGE,FILES,TOOL,SEED,STRESS,get,save,wire,digest,
                                  run,tools,Path,tempfile,json)
from test_row_stream import SOURCES,table,cmd,report,pin,terms
from hashlib import sha256
from fractions import Fraction
from random import Random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import re,sys
LIB=SOURCES/"수읽기.omni"
APP=SOURCES/"열합계.omni"
MODULES=[SOURCES/"조건찾기.omni",SOURCES/"표누적.omni",LIB,APP]
EXAMPLE=SOURCES/"주문금액.csv"
PROGRAM=OUT/"합산.obc";PACKAGE=OUT/"합산.ons";NUM=OUT/"수읽기.obc"
CALLS=("합산시작","합산누적","합산완료")

def build(w,record=False):
    sources=[]
    for i,f in enumerate(MODULES):
        src=w/f.name
        src.write_bytes(pin(f.read_text(encoding="utf8"),"omnis-number-read-1",i,not i).encode())
        sources.append(src)
    pkg=w/PACKAGE.name
    run(TOOL,"pack",pkg,*sources)
    second=w/"again.ons";run(SEED,"pack",second,*sources)
    assert pkg.read_bytes()==second.read_bytes()
    for src,dest in [(pkg,PROGRAM),(LIB,NUM)]:
        first=w/dest.name
        run(TOOL,"build",src,first)
        other=w/("seed-"+dest.name)
        run(SEED,"build",src,other)
        assert first.read_bytes()==other.read_bytes() and first.read_bytes()[8]==18
        if record and not dest.exists():dest.write_bytes(first.read_bytes())
        assert digest(first)==digest(dest)
    if record and not PACKAGE.exists():PACKAGE.write_bytes(pkg.read_bytes())
    assert digest(pkg)==digest(PACKAGE)
    return dict(tools=tools(),exe=digest(SEED),stress=digest(STRESS),source={f.name:digest(f) for f in MODULES},
                revision=json.loads(pkg.read_bytes())["revision"],files={f.name:digest(f) for f in [PACKAGE,PROGRAM,NUM]})

def primitives(w):
    src=w/"바이트.omni"
    src.write_bytes("""1 함수 크기
1-1 입력 s 종류:글자
1-2 출력 정수
1-3 반환 글자(text).byte_length(바이트길이)(s)
2 function pick
2-1 input s type:text
2-2 input n type:integer
2-3 output option<integer>
2-4 return text.바이트읽기(s,n)
3 함수 일치
3-1 출력 판정
3-2 반환 글자.byte_length("가")=3 그리고 text.byte_at("가",1)=있음(176)
4 function byte_length
4-1 input 바이트길이 type:integer
4-2 output integer
4-3 return 바이트길이+1
""".encode())
    b=w/"bytes.obc";package=w/"bytes.ons"
    run(TOOL,"build",src,b);run(TOOL,"pack",package,src)
    rebuilt=w/"again.obc";run(TOOL,"build",package,rebuilt)
    assert b.read_bytes()[8]==18
    a=w/"base.obc";run(SEED,"build",src,a)
    assert digest(a)==digest(b)
    for old in (PRE/SEED.name,PRE/"standalone"/TOOL.name):
        run(old,"run",b,"일치",code=2,error="E_OBC")
    cases=[]
    for text in ("","a","안녕!","가","가","🍵🙂",'"\\\r\n',"aé9"):
        raw=text.encode()
        for i in (-1,*range(len(raw)+1),10**82):
            params=["pick","--arg",wire(text),"--arg",str(i)]
            expected=f"있음({raw[i]})" if 0<=i<len(raw) else "없음"
            for ex,pg in ((SEED,src),(TOOL,b),(TOOL,rebuilt)):
                assert run(ex,"run",pg,*params).decode().strip()==expected
            cases.append([text,i,expected])
        assert run(TOOL,"run",b,"크기","--arg",wire(text)).strip()==str(len(raw)).encode()
    for ex,pg,how in ((SEED,src,"run"),(SEED,src,"run-ir"),(SEED,package,"run"),(TOOL,rebuilt,"run"),(STRESS,b,"run")):
        assert run(ex,how,pg,"일치").decode().strip()=="참"
        assert run(ex,how,pg,"byte_length","--arg","6").strip()==b"7"
    rejects={}
    for j,expr in enumerate(['text.byte_length(3)','text.byte_at("a",true)','text.byte_at("a",1/2)',
                            'text.byte_at(1,2)','text.byte_at("a",0)','text.byte_length("a",3)',
                            'text.byte_at("a")','text.byte_length()']):
        p=w/("reject"+str(j)+".omni")
        p.write_bytes(("1 function main\n1-1 output integer\n1-2 return "+expr+"\n").encode())
        for ex in (SEED,TOOL):
            dest=w/"bad.obc"
            run(ex,"build",p,dest,code=2,error="E_")
            assert not dest.exists()
        rejects[expr]="refused"
    # A freshly recomputed checksum is not sufficient. Independently construct
    # OBC streams with missing, superfluous and conflicting profile markers.
    from test_bytecode import body,instruction,seal,RETURN,END,MAGIC,NUMBER
    bad=w/"bad.obc"
    const=instruction(1,4,1,120)
    def custom(*parts,flag=True):
        x=body(*parts,RETURN,END)
        return seal(x[:8]+(b"\x12" if flag else b"")+x[8:])
    raw=b.read_bytes()[:-64]
    assert raw[8]==18
    bad.write_bytes(custom(const,instruction(5,1,39,4)))
    assert run(TOOL,"run",bad).strip()==b"1"
    for name,image in [
        ("prefixMissing",seal(raw[:8]+raw[9:])),("prefixExtra",custom(NUMBER)),
        ("double",seal(raw[:8]+b"\x12"+raw[8:])),
        ("wrongInput",custom(NUMBER,instruction(5,1,39,1))),
        ("wrongArity",custom(const,instruction(5,1,40,4))),
        ("wrongOutput",custom(const,instruction(5,4,39,4))),
        ("notOptional",custom(const,NUMBER,instruction(6,1,40,4,1))),
        ("lengthAsBinary",custom(const,NUMBER,instruction(6,1,39,4,1))),
        ("unknownOp",custom(const,instruction(5,1,41,4))),
        ("unsupported",custom(const,instruction(5,1,39,4),flag=False))]:
        bad.write_bytes(image)
        for ex in [SEED,TOOL]:run(ex,"run",bad,code=2,error="E_OBC")
        rejects[name]="E_OBC"
    return dict(byteCases=cases,rejected=rejects,oldReaders=2)

def expected(raw,kind):
    if not raw:return "성공(없음)"
    valid=r"[+-]?[0-9]+" if kind=="정수" else r"[+-]?(?:[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?)"
    if not re.fullmatch(valid,raw):return '실패("E_NUM_SYNTAX")'
    if "/" in raw and int(raw.split("/")[1])==0:return '실패("E_ZERO_DIVIDE")'
    return "성공(있음("+str(Fraction(raw))+"))"

def conversions():
    rng=Random(641027)
    texts=["","+","-","0","+0","-0","+00012","-00123"," 4","4 ","0.01","-0.00",".5","1.","-0.1",
           "1/6","0/3","1/0","1/00","1/2/3","/1","1/","1/-2","1/+2","-6/3","+1/2","2.0/1",
           "++1","--2","1,345","3_000","0x80","0b1","1e","1E+","1.e2","e9","1/2e3","1e-3",
           "-001.23E+005","NaN","Inf","\\n","한","١","０","−0","1\u200b0","1\n","1/2.0","1.0.0",
           "😅","3원","1+2","진행()","18446744073709551616","-9223372036854775809","9007199254740993"]
    for _ in range(84):
        v=rng.randrange(10**rng.randint(1,85));n=rng.randrange(1,10**rng.randint(1,18))
        texts.append(rng.choice(["+","-",""])+rng.choice([str(v),f"{v}/{n}",f"{v}.{n}",f"{v}.{n}e{rng.randint(-17,17):+}"]))
    pairs=[(s,k,expected(s,k)) for s,k in product(texts,["정수","분수"])]
    for n in (15,16,17,31,32,33,96,201,2048,4095,4096):
        for k in ("정수","분수"):pairs.append(("9"*n,k,"성공(있음("+"9"*n+"))"))
    for raw,k,answer in [("1e4095","분수","1"+"0"*4095),("1e-4095","분수","1/1"+"0"*4095),
         ("0."+"0"*4094+"1","분수","1/1"+"0"*4095),("9"*4096+"/"+"9"*4096,"분수","1")]:
        pairs.append((raw,k,"성공(있음("+answer+"))"))
    for raw,k in [("9"*4097,"정수"),("0"*4097,"분수"),("1/"+"8"*4097,"분수"),
                  ("1e4096","분수"),("1e-4096","분수"),("0.1e-4095","분수"),("1e"+"9"*200,"분수")]:
        pairs.append((raw,k,'실패("E_NUM_LIMIT")'))
    def test(pair):
        s,k,ans=pair;fn="수읽기::"+k+"읽기"
        for exe,pg in [(TOOL,NUM),(SEED,LIB)]:
            out=run(exe,"run",pg,fn,"--arg",wire(s)).decode().strip()
            assert out==ans,(k,s[:30],ans[:60],out[:60])
        return dict(kind=k,raw=s,expected=ans)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(test,pairs))

def args(amount="단가",qty="수량",key="상품",where=(),limit=256):
    def option(x):return "없음" if x is None else "있음("+wire(x)+")"
    return [a for v in [wire(amount),option(qty),option(key),terms(where),str(limit)]for a in ["--arg",v]]

def check_table(d):
    root=d["root"]
    assert root["type"]=="result<합산표,표문제>"
    f=root["payload"]["fields"]
    if root["tag"]=="err":
        assert set(f)=={"코드","행번호","열이름"} and "총합" not in f
        return dict(code=f["코드"]["value"],row=int(f["행번호"]["value"]),field=f["열이름"]["value"])
    assert root["tag"]=="ok" and d["phase"]=="finish"
    total=f["총합"]
    assert total["type"]=="option<rational>"
    count=int(f["선택행"]["value"])
    assert total["tag"]==("some" if count else "none")
    assert int(f["읽은행"]["value"])==d["rows"]
    items=[]
    for group in f["항목들"]["list"]:
        entry=group["fields"]
        items.append([entry["이름"]["value"],int(entry["행수"]["value"]),entry["합계"]["value"]])
    return dict(rows=d["rows"],matched=count,total=total["payload"]["value"] if count else None,groups=items)

def compute(data,amount="단가",qty="수량",key="상품",where=(),limit=256):
    result={};total=Fraction();n=0
    for row in data[1:]:
        item=dict(zip(data[0],row,strict=True))
        if any(item[k]!=v for k,v in where):continue
        money=Fraction(item[amount])*(int(item[qty]) if qty else 1)
        total+=money;n+=1
        if key is not None:
            group=result.setdefault(item[key],[0,Fraction()])
            group[0]+=1;group[1]+=money
    return dict(rows=len(data)-1,matched=n,total=str(total) if n else None,
                groups=[[k,n,str(t)] for k,(n,t) in result.items()])

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d)
        info=build(folder,"--record" in sys.argv)
        print("PASS build",flush=True)
        access=primitives(folder)
        print("PASS byte checks",len(access["byteCases"]),flush=True)
        numbers=conversions()
        print("PASS conversions",len(numbers))
        checks=dict(build=info,access=access,numbers=numbers)
        if "--record" in sys.argv:save("reader",checks)
        assert checks==get("reader")
