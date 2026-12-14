"""Exercise every operator form and width in real compiled code. No simulated VM replies."""
from test_operand_view import (ROOT,EXE,BEFORE,OLD_BUILD,checked,digest,base,sys,save,build,
    tempfile,Path,fixed_id,pin,verify,json,Counter,decode,SYMBOLS,SAMPLE,star,setup,stats)
from fractions import Fraction
import re

def forms():
    yield "integer","+7","7"
    yield "integer","-5","-5"
    for op,expected in zip("+-*/%^",("10","4","21","7/3","1","343"),strict=True):
        yield ("rational"if op=="/"else "integer"),f"7{op}3",expected
    for op,result in zip(("=","!=","<",">","<=",">="),(0,1,1,0,1,0),strict=True):
        yield "boolean","2 "+op+" 3","참"if result else"거짓"
    yield "boolean","참 and 거짓","거짓"
    yield "logic","논리.모름 or false","모름"
    yield "boolean","not 거짓","참"
    yield "integer","list.length([2,3])","2"
    yield "option<integer>","list.at([3,4],2)","있음(4)"
    yield "list<integer>","list.append([5],7)","[5, 7]"
    yield "boolean","observation.structural_equal(observation<integer>.unknown_value(\"a\"),observation<integer>.unknown_value(\"a\"))","참"
    for name,expected in (("of","7"),("checked","성공(7)"),("wrap","1"),("saturate","255")):
        yield ("result<unsigned<8>,text>"if name=="checked"else "unsigned<8>"),"unsigned<8>."+name+("(7)"if name in ("of","checked")else "(257)"),expected
    yield "integer","integer.widen(unsigned<8>.of(255))","255"
    for op,args,x,y in [("add","255,2",1,255),("sub","1,3",254,0),("mul","128,2",0,255)]:
        for method,expected in [("wrap",x),("saturate",y)]:
            yield "unsigned<8>",f"unsigned<8>.{method}_{op}({args})",str(expected)
    for op,expected in [("bit_and","001"),("bit_or","111"),("bit_xor","110")]:
        yield "bits<3>",f"bits.{op}(0b011,0b101)","0b"+expected
    yield "bits<3>","bits.bit_not(0b001)","0b110"
    yield "result<bits<3>,text>","bits.shift_left(0b001,2)","성공(0b100)"
    yield "result<bits<3>,text>","bits.shift_right(0b100,2)","성공(0b001)"
    yield "bits<5>","bits.concat(0b01,0b001)","0b01001"
    yield "result<bits<2>,text>","bits<2>.slice(0b101,1)","성공(0b10)"
    yield "signed<4>","signed<4>.reinterpret(0b1111)","-1"
    yield "integer",'text.byte_length("가🧩")',"7"
    yield "option<integer>",'text.byte_at("ABC",1)',"있음(66)"
    yield "text",'text.join(["별","빛"])',"별빛"
    yield "result<text,text>","text.from_utf8([65])",'성공("A")'
def special():
    large=10**140+13
    yield "integer",str(large),str(large)
    yield "rational",f"{large} / 7",str(Fraction(large,7))
    yield "rational","0.125 + 0.375","1/2"
    yield "rational","0.1 + 0.2","3/10"
    yield "text",'""',""
    yield "text",r'"앞\n\"뒤\\🧩"','앞\n"뒤\\🧩'
    yield "text",'"unknown"',"unknown"
    yield "logic","논리.모름","모름"
    yield "text",'"+"',"+"
    for n in (127,128,16383,16384):
        yield "integer",'text.byte_length("'+"가"*(n//3)+"x"*(n%3)+'")',str(n)
def run_cases(w,tag,items):
    folder=w/tag;folder.mkdir()
    src=folder/(tag+".omni")
    raw="".join(f"{i} 함수 case{i}\n{i}-1 output {kind}\n{i}-2 반환 {expr}\n"for i,(kind,expr,want)in enumerate(items,1))
    src.write_bytes(pin(raw,tag,1,True).encode())
    image,rows,obj,r=build(folder,src)
    ops=Counter((y["data"],len(y["inputs"]))for y in rows if y["inputs"])
    queries=0;answers=[]
    for i,(kind,expr,expected)in enumerate(items,1):
        args=["run",image,f"case{i}"]
        for binary in (BEFORE,EXE):
            actual=checked(binary,*args).stdout.decode().replace("\r","").rstrip("\n")
            assert actual==expected,(kind,expr[:120],actual,expected)
        answers.append(expected)
        if tag!="width"or i%4==0:
            doc=json.loads(checked(EXE,"layout",src,"--operands",fixed_id(f"{tag}/1/{i}")).stdout)
            verify(image,doc,rows)
            queries+=1
    return dict(image=digest(image),source=digest(src),stats=r,queries=queries,answers=answers,
                forms=sorted([op,n,count]for (op,n),count in ops.items()))
def widths():
    for width in range(1,65):
        for n in (0,1,1<<(width-1),(1<<width)-1):
            text="0b"+format(n,"0"+str(width)+"b")
            yield f"bits<{width}>",text,text
def faults(w):
    data=(EXE.parent/"contracts.omni").read_text("utf8")
    changes=[('missing','    연산표시(symbol:"^",unary:거짓,binary:참),\n',''),
        ('alias','symbol:"shift_left"','symbol:"shift_right"'),
        ('binary','symbol:"+",unary:참,binary:참','symbol:"+",unary:참,binary:거짓'),
        ('unary','symbol:"-",unary:참,binary:참','symbol:"-",unary:거짓,binary:참'),
        ('inert','symbol:"join",unary:참,binary:거짓','symbol:"join",unary:거짓,binary:거짓'),
        ('mismatch','symbol:"not",unary:참,binary:거짓','symbol:"not",unary:거짓,binary:참'),
        ('decimal','form:"integer"','form:"rational"'),
        ('boolean','form:"boolean",limit:1','form:"boolean",limit:2'),
        ('unknown','form:"logic",limit:2','form:"logic",limit:1'),
        ('truncated','form:"text",limit:1048576','form:"text",limit:255'),
        ('negative','form:"rational",limit:1048576','form:"rational",limit:-1'),
        ('over','form:"integer",limit:1048576','form:"integer",limit:1048577'),
        ('short','933-4 반복 방식:정해진횟수 횟수:8','933-4 반복 방식:정해진횟수 횟수:7'),
        ('wide','form:"bits",limit:bytes','form:"bits",limit:bytes+1'),
        ('unexpected','form:"bits",limit:bytes','form:"other",limit:bytes'),
        ('partial','933 함수 값기록','933 함수 다른이름')]
    result={}
    for name,a,b in changes:
        assert data.count(a)==1,(a,data.count(a))
        src=w/"checker.omni";image=w/(name+".obc");dest=w/"unpublished.obc"
        src.write_bytes(data.replace(a,b).encode())
        checked(ROOT/"build/omnis.exe","build",src,image)
        p=base.execute(EXE,"build",SAMPLE,dest,"--checker",image)
        assert p.returncode==2 and not p.stdout and not dest.exists()and not list(w.glob("*.omnis-*")),(name,p.stderr)
        error=re.search(rb"\bE_[A-Z_]+\b",p.stderr).group().decode()
        assert error==("E_NAME"if name=="partial"else "E_OPERAND"),(name,error)
        result[name]=dict(image=digest(image),error=error)
    return result
def negatives(w):
    out=[]
    for k,expr,code in [("bits<64>","0b"+"1"*65,"E_WIDTH"),("integer",'1+"1"',"E_TYPE"),
            ("rational","1/0","E_ZERO_DIVIDE"),("integer","1%0","E_ZERO_DIVIDE"),
            ("integer","1+거짓","E_TYPE"),("integer","논리.모름","E_TYPE"),
            ("integer","1.00","E_TYPE"),("integer","3.14","E_TYPE"),
            ("bits<2>","0b01_","E_BITS"),("integer","1-","E_SYNTAX")]:
        src=w/"invalid.omni"
        src.write_bytes(pin(f"1 function main\n1-1 출력 {k}\n1-2 반환 {expr}","bad",1,True).encode())
        baseargs=["go",src]
        diag=checked(BEFORE,*baseargs,fail=code).stderr
        assert checked(EXE,*baseargs,fail=code).stderr==diag and b":4 [1-2]"in diag
        dst=w/f"bad{len(out)}.obc"
        if code=="E_ZERO_DIVIDE":
            checked(EXE,"build",src,dst)
            assert checked(EXE,"run",dst,fail=code).stderr==checked(BEFORE,"run",dst,fail=code).stderr
        else:
            p=w/"never.obc"
            assert checked(EXE,"build",src,p,fail=code).stderr==checked(BEFORE,"build",src,p,fail=code).stderr
            assert not p.exists()
        out.append(dict(source=digest(src),error=diag.decode().split("invalid.omni")[-1].strip()))
    return out

def run(w):
    r=dict(binary=digest(EXE))
    for name,cases in (("forms",forms),("special",special),("width",widths)):
        r[name]=run_cases(w,name,list(cases()))
    ops={(k,n)for k,n,count in r["forms"]["forms"]}
    assert len(ops)==45 and {k for k,n in ops}==set(SYMBOLS)
    assert r["width"]["stats"]["writerBits"]==256
    a=w/"old.obc";b=w/"new.obc"
    checked(BEFORE,"build",SAMPLE,a)
    s=json.loads(checked(EXE,"build",SAMPLE,b,"--using",OLD_BUILD.parent,"--stats").stdout)
    assert s["operands"]=="legacy" and s["instructions"]=="omnis" and digest(a)==digest(b)
    r["legacy"]=dict(digest=digest(a),answers=s["operands"])
    r["faults"]=faults(w)
    r["errors"]=negatives(w)
    return r
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=run(Path(d))
    save("codec",result)
    print("PASS",len(result["forms"]["forms"]),len(result["faults"]))
