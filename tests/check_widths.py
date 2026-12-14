"""Check the emitted pair, narrowed result and separate failure flag on an independent CPU."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from unittest.mock import patch
import json,sys,tempfile,operator
from build_widths import ROOT,BASE,BIN,DEST,previous,PARENT,digest,execute
import check_arithmetic as prior
from check_arithmetic import T0,T1,T2,A0,PC,uc,independent,driver,read,wire,many,SAMPLE,prev,MASK
from test_rv64 import UC_RISCV_REG_SP as SP, program
import reference_widths as ref

OPS={"+":operator.add,"-":operator.sub,"*":operator.mul}


def expected(w,u,op,mode,a,b):
    lo=0 if u else -(1<<(w-1))
    hi=lo+(1<<w)-1
    n=OPS[op](a,b)
    modulo=(n-lo)%(1<<w)+lo
    limited=min(hi,max(lo,n))
    fail=mode==1 and n!=limited
    return n,limited if mode==2 else modulo,fail


def inputs(w,u):
    lo=0 if u else -(1<<(w-1))
    hi=lo+(1<<w)-1
    rng=Random(123*w+u)
    return [(hi,1 if hi else -1),(lo,1 if hi else -1),(hi,hi),(lo,lo),(lo,hi),(hi,lo),
            (0,hi),(hi,0),(0,lo),(0,0),(lo+1,hi-1),(hi-1,lo+1)]+[
            (rng.randint(lo,hi),rng.randint(lo,hi)) for _ in range(8)]


def native(widths):
    control=ref.collect(widths=widths)
    counter=Counter()
    examples=[]
    checks=sha256()
    ROM=65536
    RAM=0x200000
    def visit(w,raw,key,policy,start,mid,end):
        op,u,low=key
        assert u==policy[0]
        mode=min(2,policy[1])
        assert low==(mode==0)
        m=uc.Uc(uc.UC_ARCH_RISCV,uc.UC_MODE_RISCV64)
        m.mem_map(ROM,(len(raw)+4095)&~4095,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
        m.mem_write(ROM,raw)
        m.mem_map(RAM,4096,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
        m.reg_write(SP,RAM)
        # A checked result has one final store to SP, independent of payload.
        if mode==1:
            last=int.from_bytes(raw[end-4:end],"little")
            assert ref.fields(last)[0]==35
            slot=(last>>25)*32+((last>>7)&31)
            assert slot<2048 and slot%8==0
        for i,(a,b) in enumerate(inputs(w,u)):
            n,v,fail=expected(w,u,op,mode,a,b)
            for reg,val in ((T0,a),(T1,b),(T2,0xdeadbeef),(A0,0x87654321)):
                m.reg_write(reg,val&MASK)
            if mode==1:
                m.mem_write(RAM+slot,b"\xAA"*8)
            m.emu_start(ROM+start,ROM+mid,count=8)
            assert m.reg_read(PC)==ROM+mid
            assert m.reg_read(T0)==a&MASK and m.reg_read(T1)==b&MASK
            assert m.reg_read(T2)==n&MASK
            assert m.reg_read(A0)==(0x87654321 if low else (n>>64)&MASK)
            m.emu_start(ROM+mid,ROM+end,count=18)
            assert m.reg_read(PC)==ROM+end and m.reg_read(T0)==v&MASK,(key,w,mode,a,b,n,v)
            if mode==1:
                assert int.from_bytes(m.mem_read(RAM+slot,8),'little')==int(fail)
            kind="fit" if v==n else ["wrap","range","saturate"][mode]
            counter[kind]+=1
            checks.update(wire([w,op,u,mode,a,b,n,v,fail]).encode())
            if i<6:
                examples.append([w,u,op,mode,i,str(a),str(b),str(n),"E_RANGE" if fail else str(v)])
    data=ref.collect(BIN,widths,visit)
    assert data==control
    assert sum(counter.values())==len(widths)*18*20
    return dict(counts=dict(counter),total=sum(counter.values()),examples=examples,
                digest=checks.hexdigest(),images=data[2]),control


def plans(control):
    pair,policy,_=control
    assert ref.header(control)==ref.HEADER.read_bytes()
    jobs=[("주소::두칸산술",[wire(op),str(u),str(low)],"성공("+str(pair[op,u,low])+")") for op,u,low in ref.KEYS]
    jobs.extend(("주소::폭맞춤",list(map(str,k)),"성공("+str(policy[k])+")") for k in ref.WIDTHS)
    good=len(jobs)
    for name,fields,err in [("두칸산술",["/",0,1],"OP"),("두칸산술",["%",1,0],"OP"),
            ("두칸산술",["+",2,1],"MODE"),("두칸산술",["-",0,-1],"MODE"),
            ("폭맞춤",[0,0,0],"WIDTH"),("폭맞춤",[65,1,2],"WIDTH"),("폭맞춤",[10**60,0,0],"WIDTH"),
            ("폭맞춤",[8,2,1],"MODE"),("폭맞춤",[64,1,4],"MODE"),("폭맞춤",[1,0,3],"MODE")]:
        jobs.append(("주소::"+name,list(map(wire,fields)),f'실패("E_RV_{err}")'))
    for i in range(0,len(jobs),24):
        subset=jobs[i:i+24]
        r=many(DEST/"relocation.obc",[(n,a) for n,a,_ in subset],exe=BIN)
        assert [x["value"] for x in r]==[v for _,_,v in subset]
    return dict(accepted=good,rejected=len(jobs)-good)


def end_to_end():
    out=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        p=work/"계산.omni"
        def compare(source,want):
            j=len(out)
            p.write_bytes(source.encode())
            images=[]
            for k,exe in enumerate([PARENT,BIN]):
                dest=work/f"{j}-{k}.bin"
                execute(exe,"build",p,dest,"--rv64")
                images.append(dest.read_bytes())
            assert images[0]==images[1] and independent(images[1])[0]==want
            assert execute(BIN,"run-rv64",dest)==execute(BIN,"run",p)==want
            out.append(dict(result=want,image=digest(dest),source=digest(p)))
        for w,u,op,a,b in [(8,1,"+",255,1),(1,0,"-",0,-1),(64,1,"*",(1<<64)-1,(1<<64)-1),
                           (64,0,"*",-1,-(1<<63)),(32,1,"-",0,1),(4,0,"+",3,2)]:
            t=ref.ty(w,u)
            for mode in (1,2,0):
                n,v,fail=expected(w,u,op,mode,a,b)
                want=('실패("E_RANGE")' if fail else f"성공({n})") if mode==1 else str(v)
                compare(program(ref.expr(t,op,mode,a,b),f"result<{t},text>" if mode==1 else t),want)
        for expr,t,want in [
            ("-signed<8>.of(-128)","result<signed<8>,text>",'실패("E_RANGE")'),
            ("unsigned<4>.checked(-1)","result<unsigned<4>,text>",'실패("E_RANGE")'),
            ("signed<1>.saturate(123)","signed<1>","0"),
            ("unsigned<8>.wrap(-1)","unsigned<8>","255")]:
            compare(program(expr,t),want)
    return out


def widths():
    stats,control=native(range(1,65))
    return dict(compiler=digest(BIN),parent=digest(PARENT),plans=plans(control),
                integration=end_to_end(),**stats)


def inherit(fn):
    with patch.multiple(prior,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def checked():
    data=inherit(prior.checked)
    data["widths"]=widths()
    return data


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    if "--smoke" in sys.argv:
        print(native([1,8,32,64])[0]["counts"])
        print(len(end_to_end()))
    else:
        data=inherit(lambda:prior.inherit(prev.legacy)) if "--legacy" in sys.argv else checked()
        for key,result in data.items():
            path=BASE/(key+".json")
            if "--record" in sys.argv:
                driver.sealed(path,result)
            assert read(path)==result
            print("PASS",key,digest(path))
