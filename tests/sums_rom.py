"""Native nested sums and checked indexing. Test output, raw words and the call boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json,sys,subprocess,itertools
from build_rom import BIN,BASE,ROOT,PARENT,DEST,digest,execute
from check_frames import driver,read,many,wire
import test_rv64 as rv
from test_rv64 import uc,program,UC_RISCV_REG_A0,UC_RISCV_REG_A1,UC_RISCV_REG_A2,UC_RISCV_REG_PC

SENSOR=ROOT/"src/states/센서.omni"
CONTACT=ROOT/"examples/values/연락처.omni"
SAMPLES=[
    (SENSOR,"영점","성공(확인(있음(0)))"),
    (SENSOR,"빈칸","성공(확인(없음))"),
    (SENSOR,"대기중",'성공(미확인("응답 대기"))'),
    (SENSOR,"끊김",'실패("연결 끊김")'),
    (SENSOR,"영점안내","측정 완료"),(SENSOR,"빈칸안내","등록된 측정값 없음"),
    (SENSOR,"대기안내","응답 대기"),(SENSOR,"실패안내","연결 끊김"),
    (CONTACT,"등록예제","내선 204"),(CONTACT,"주함수","등록된 연락처 없음"),
    (CONTACT,"미확인예제","전화번호 확인 권한이 없음"),(CONTACT,"실패예제","조회 요청 실패")]
CODES=["","있음","없음","확인","미확인","성공","실패"]


def raw_image(elf):
    assert elf[:4]==b"\x7fELF"
    offset=int.from_bytes(elf[72:80],"little")
    size=int.from_bytes(elf[96:104],"little")
    payload=int.from_bytes(elf[152:160],"little") if elf[56]==2 else 0
    assert offset+size==len(elf)
    return elf[offset:]+elf[176:176+payload]


def unpack(data):
    if data[:4]!=(0x4f400013).to_bytes(4,"little"):
        return data,b""
    parts=[int.from_bytes(data[i:i+4],"little") for i in range(4,20,4)]
    assert all(v&0x800fffff==19 for v in parts)
    a,b,c,d=[v>>20 for v in parts]
    assert len(data)==a+(b<<11)+c+(d<<11)
    return data[:a+(b<<11)],data[a+(b<<11):]


def machine(data):
    data,pool=unpack(data)
    m=uc.Uc(uc.UC_ARCH_RISCV,uc.UC_MODE_RISCV64)
    m.mem_map(65536,(len(data)+4095)&~4095,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
    m.mem_write(65536,data)
    if pool:
        m.mem_map(0x110000,(176+len(pool)+4095)&~4095,uc.UC_PROT_READ)
        m.mem_write(0x1100b0,pool)
    m.mem_map(0x200000,131072,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
    try:
        m.emu_start(65536,65536+len(data),timeout=8000000,count=100000)
    except uc.UcError as e:
        assert e.errno==uc.UC_ERR_INSN_INVALID,e
    else:
        raise AssertionError("missing EBREAK")
    pc=m.reg_read(UC_RISCV_REG_PC)
    assert bytes(m.mem_read(pc,4))==b"\x73\x00\x10\x00"
    a,tag,flags=[m.reg_read(k) for k in (UC_RISCV_REG_A0,UC_RISCV_REG_A1,UC_RISCV_REG_A2)]
    leaf=tag%256
    route=[]
    header=tag//256
    while header:
        header,code=divmod(header,8)
        assert 1<=code<=6
        route.append(code)
    if route:
        assert flags==sum(2**i for i,c in enumerate(route) if c in [2,4,6])
    if leaf==13:
        if a:
            lo,hi=(0x1100b0,0x1100b0+len(pool)) if pool else (0x200000,0x200400)
            assert lo<=a<=hi-8 and a%8==0
            size=int.from_bytes(m.mem_read(a,8),"little")
            assert a+8+size<=hi
            text=bytes(m.mem_read(a+8,size)).decode() if size else ""
        else:
            assert not pool
            text="E_RANGE"
        result=json.dumps(text,ensure_ascii=False) if route else text
    elif leaf==14:
        assert route[-1]==2 and a==0
        result=""
    elif leaf in (0,7):
        result=str(a-2**64 if leaf==0 and a>=2**63 else a)
    elif leaf in (1,2):
        assert a<=leaf
        result=["거짓","참","모름"][a]
    elif 64<=leaf<=127:
        assert a<2**(leaf-63)
        result="0b"+format(a,"0"+str(leaf-63)+"b")
    elif not route and leaf in (8,9):
        assert flags in (0,1)
        result='실패("E_RANGE")' if flags else "성공("+str(a-2**64 if leaf==8 and a>=2**63 else a)+")"
    else:
        raise ValueError((a,tag,flags))
    for c in reversed(route):
        result=CODES[c] if c==2 else CODES[c]+"("+result+")"
    return dict(result=result,tag=tag,route=route,flag=flags if route else None,word=a)


def run_case(p,src,entry,expected,sample=False):
    image=p/"out.elf"
    obj=p/"basic.obc"
    assert execute(BIN,"run",src,entry)==expected,(entry,expected)
    execute(BIN,"build",src,obj)
    assert execute(BIN,"run",obj,entry)==expected
    execute(BIN,"build",src,image,"--rv64",entry)
    raw=raw_image(image.read_bytes())
    check=machine(raw)
    assert check["result"]==expected,(entry,expected,check)
    assert execute(BIN,"run-rv64",image)==expected
    if sample:
        assert execute(PARENT,"run",src,entry)==expected
        legacy=p/"old.bin"
        execute(PARENT,"build",src,legacy,"--rv64",entry)
        assert execute(PARENT,"run-rv64",legacy)==execute(BIN,"run-rv64",legacy)==expected
        assert machine(legacy.read_bytes())["result"]==expected
        old=p/"old.elf"
        execute(PARENT,"build",src,old,"--rv64",entry)
        assert execute(BIN,"run-rv64",old)==expected
        output=p/"direct.bin"
        execute(BIN,"build",src,output,"--rv64",entry)
        assert output.read_bytes()==raw
        assert execute(BIN,"verify-rv64",image,src,entry)==expected
        stats=json.loads(execute(BIN,"run-rv64",output,"--stats"))
        assert stats["value"]==expected
        step=json.loads(execute(BIN,"profile-rv64",image,src,entry))
        details=json.loads(execute(BIN,"explain-rv64",src,entry))
        code,table=unpack(raw)
        assert step["sha256"]==details["map"]["sha256"]==sha256(code).hexdigest()
        if table:
            assert step["textSha256"]==details["map"]["text"]["sha256"]==sha256(table).hexdigest()
            assert step["textBytes"]==len(table)
        assert details["addressRules"]==digest(DEST/"relocation.obc")
    return dict(entry=entry,source=digest(src),object=digest(obj),image=digest(image),
                raw=sha256(raw).hexdigest(),size=len(raw),**check)


def rules():
    good=[]
    for depth in (1,2,3,4,8,16):
        for c in (1,3,4,5,6):
            for leaf in (0,1,2,7,13,64,127):
                path=[c]*depth
                mask=(2**depth-1) if c%2==0 else 0
                good.append(("상태경로",[path,leaf],[mask,leaf+256*sum(c*8**i for i in range(depth))]))
        good.append(("상태경로",[[1]*(depth-1)+[2],14],[2**(depth-1),14+256*(sum(8**i for i in range(depth-1))+2*8**(depth-1))]))
    for width,sign in itertools.product(range(1,65),[0,1]):
        for n in range(1,64//width+1):
            shift=64-width
            good.append(("안전조회",[n,width,sign],[n,width,shift,shift+1024*(sign and shift>0)]))
    bad=[("상태경로",[seq,leaf],reason) for seq,leaf,reason in (
        ([1]*17,0,"DEPTH"),([0],1,"PATH"),([7],1,"PATH"),([2,3],1,"PATH"),([2],0,"EMPTY"),
        ([],14,"EMPTY"),([1],14,"EMPTY"),([1],128,"LEAF"),([5],3,"LEAF"))]
    bad.extend(("안전조회",list(values),"ARRAY") for values in ((0,8,0),(1,0,0),(2,33,0),(1,65,0),(1,1,-1),(1,1,2)))
    rows=good+bad
    for start in range(0,len(rows),24):
        group=rows[start:start+24]
        replies=many(DEST/"relocation.obc",[("주소::"+name,list(map(wire,args))) for name,args,_ in group],exe=BIN)
        for response,(_,_,v) in zip(replies,group,strict=True):
            assert response["value"]==(f'실패("E_RV_{v}")' if isinstance(v,str) else "성공("+str(v)+")"),response
    return dict(accepted=len(good),rejected=len(bad),cases=sha256(wire(rows).encode()).hexdigest())


def extra_sources():
    yield "right",program("err(some(-5))","result<integer,option<integer>>"),"실패(있음(-5))"
    yield "rightNone",program("err(none)","result<integer,option<integer>>"),"실패(없음)"
    yield "someUnknown",program("some(논리.모름)","option<logic>"),"있음(모름)"
    yield "inner",program('ok(err("내부"))',"result<result<integer,text>,text>"),'성공(실패("내부"))'
    yield "outer",program('err("내부")',"result<result<integer,text>,text>"),'실패("내부")'
    yield "zeroError",program('err(0)',"result<integer,integer>"),'실패(0)'
    yield "text",program('some("한글\\\\a\\\"b")',"option<text>"),'있음("한글\\\\a\\\"b")'
    yield "empty",program('some("")',"option<text>"),'있음("")'
    yield "propagate",'''1 function main
1-1 output result<option<integer>,option<integer>>
1-2 const x type:result<integer,option<integer>> value:err(none)
1-3 return ok(some(propagate(x)))
''',"실패(없음)"
    yield "overflow",program("some(unsigned<8>.checked(-1))","option<result<unsigned<8>,text>>"),'있음(실패("E_RANGE"))'
    yield "edge",program('some(unsigned<64>.of(18446744073709551615))',"option<unsigned<64>>"),'있음(18446744073709551615)'
    yield "min",program("some(-9223372036854775808)","option<integer>"),"있음(-9223372036854775808)"
    yield "compare",program('"가나다"="가나다"',"boolean"),"참"
    yield "deep",program('some('*16+'0'+')'*16,"option<"*16+"integer"+">"*16),"있음("*16+"0"+")"*16
    yield "mixed",'''1 function main
1-1 output result<option<integer>,text>
1-2 var a type:option<integer> value:some(34)
1-3 set target:a value:none
1-4 return 전달(last:some(-77),first:ok(a))
2 function 전달
2-1 input first type:result<option<integer>,text>
2-2 input last type:option<integer>
2-3 output result<option<integer>,text>
2-4 const x value:propagate(first)
2-5 return ok(last)
''',"성공(있음(-77))"
    yield "maxText",program('"'+("a"*1016)+'"',"text"),"a"*1016
    for width in (1,2,3,5,8,16,31,32,33,63,64):
        size=min(5,64//width)
        typ=f"signed<{width}>"
        numbers=[0]*size
        numbers[-1]=-(1<<(width-1))
        items=",".join(f"{typ}.of({n})" for n in numbers)
        for pos in sorted({-2**63,-1,0,size-1,size,2**63-1}):
            expr=f"array.at(array<{typ},{size}>.of({items}),{pos})"
            expected="없음" if pos<0 or pos>=size else f"있음({numbers[pos]})"
            yield f"{width}-{pos}",program(expr,"option<"+typ+">"),expected
    yield "boolArray",program("array.at(array<boolean,2>.of(true,false),1)","option<boolean>"),"있음(거짓)"
    yield "bitArray",program("array.at(array<bits<4>,2>.of(0b0011,0b1010),1)","option<bits<4>>"),"있음(0b1010)"


def run():
    samples=[]
    extra=[]
    refusal=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        home=Path(d)
        for src,entry,expected in SAMPLES:
            p=home/entry
            p.mkdir()
            samples.append(run_case(p,src,entry,expected,True))
        print("PASS examples",len(samples),flush=True)
        for key,body,expected in extra_sources():
            p=home/key
            p.mkdir()
            src=p/"추가.omni"
            src.write_bytes(body.encode())
            try:
                extra.append(dict(key=key,**run_case(p,src,"main",expected)))
            except Exception:
                print(key,body[:400],flush=True)
                raise
        for name,body,code in [("nested",program('some('*17+'0'+')'*17,"option<"*17+"integer"+">"*17),"E_RV_DEPTH"),
            ("list",program("some([1])","option<list<integer>>"),"E_RV_TYPE"),
            ("wide",program("array.at(array<unsigned<64>,2>.of(unsigned<64>.of(0),unsigned<64>.of(1)),1)","option<unsigned<64>>"),"E_RV_TYPE")]:
            src=home/(name+".omni")
            src.write_bytes(body.encode())
            exe=src.with_suffix(".elf")
            execute(BIN,"run",src)
            execute(BIN,"build",src,exe,"--rv64",fail=code)
            assert not exe.exists()
            refusal.append(dict(name=name,source=digest(src),error=code))
    return dict(binary=digest(BIN),reference=digest(PARENT),samples=samples,extra=extra,refusal=refusal,rules=rules())


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=run()
    path=BASE/"state-cases.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print(len(data["extra"]),len(data["refusal"]),data["rules"])
