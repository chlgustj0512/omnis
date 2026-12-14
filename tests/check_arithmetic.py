"""Exercise every captured instruction sequence with fresh register values.
The arithmetic oracle uses Python integers, not the native backend or board.
"""
from collections import Counter
from random import Random
from hashlib import sha256
from pathlib import Path
import operator,sys,json,tempfile
from unittest.mock import patch
from build_arithmetic import ROOT,INPUT,BASE,DEST,BIN,PARENT,previous,execute,digest
import check_constants as existing
from check_constants import read,driver,independent,wire,many,SAMPLE,prev
from test_rv64 import uc,program,MIN,MAX
from unicorn.riscv_const import (UC_RISCV_REG_T0 as T0,UC_RISCV_REG_T1 as T1,UC_RISCV_REG_T2 as T2,
                                UC_RISCV_REG_PC as PC,UC_RISCV_REG_A1 as A1,UC_RISCV_REG_A0 as A0)
import reference_arithmetic as ref

MASK=(1<<64)-1
CMP={"=":operator.eq,"!=":operator.ne,">":operator.gt,">=":operator.ge,"<":operator.lt,"<=":operator.le}


def oracle(op,a,b):
    if op in CMP:
        return int(CMP[op](a,b)),0
    if op=="%":
        if b==0:
            return None,10
        n=(-1 if a<0 else 1)*(abs(a)%abs(b))
    else:
        n={"+":operator.add,"-":operator.sub,"*":operator.mul}[op](a,b)
    return (n,0) if MIN<=n<=MAX else (None,3)


def vectors(raw,record):
    op,u=record["op"],record["unsigned"]
    edge=[MIN,MIN+1,-(1<<62),-3037000500,-3037000499,-2048,-2,-1,0,1,2,2047,2048,3037000499,3037000500,1<<62,MAX-1,MAX]
    rng=Random(122)
    cases=[(a,b) for a in edge for b in edge]+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(256)]
    cases.extend((a,0) for a in range(-8,9))
    start=65536+record["offset"]
    limit=start+4*len(record["words"])
    machine=uc.Uc(uc.UC_ARCH_RISCV,uc.UC_MODE_RISCV64)
    machine.mem_map(65536,4096,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
    machine.mem_write(65536,raw)
    counts=Counter()
    results=[]
    examples=[]
    showcase=[(MAX,1),(MIN,-1),(-1,1),(3037000500,3037000500),(-2048,0),(2048,-1),(-1,-1),(1,2),(0,0),(MIN,MAX),(-3037000499,3037000499)]
    for k,(a,b) in enumerate(cases):
        if u:
            a,b=a&MASK,b&MASK
        want,reason=oracle(op,a,b)
        for r,v in [(T0,a),(T1,b),(T2,0xdeadbeef^k),(A0,k),(A1,-1)]:
            machine.reg_write(r,v&MASK)
        try:
            machine.emu_start(start,limit,count=12)
        except uc.UcError as error:
            assert error.errno==uc.UC_ERR_INSN_INVALID,error
        pc=machine.reg_read(PC)
        if reason:
            assert pc<limit and bytes(machine.mem_read(pc,4))==b"\x73\x00\x10\x00"
            assert machine.reg_read(A1)==reason,(op,a,b,pc)
            counts["range" if reason==3 else "divisionByZero"]+=1
        else:
            assert pc==limit and machine.reg_read(T2)==want&MASK,(op,a,b,pc,want)
            counts["results"]+=1
        assert machine.reg_read(T0)==a&MASK and machine.reg_read(T1)==b&MASK
        if k<len(edge)**2 and cases[k] in showcase:
            examples.append(dict(case=showcase.index(cases[k]),a=str(a),b=str(b),answer=str(want) if not reason else {3:'E_RV_RANGE',10:'E_ZERO_DIVIDE'}[reason],stop=(pc-start)//4))
        results.append([a,b,want,reason,pc-start])
    assert len(examples)==len(showcase)
    return dict(cases=len(results),counts=dict(counts),show=sorted(examples,key=lambda s:s['case']),sha=sha256(wire(results).encode()).hexdigest())


def integration(w):
    # Compare new and previous reports, including actual source attribution.
    samples=[("+",MAX,1),("-",MIN,1),("*",MIN,-1),("*",3037000500,3037000500),
             ("%",7,0),("%",MIN,-1),("%",-17,5),("%",17,-5),("%",-17,-5),
             ("+",MAX,-1),("-",MIN,-1),("*",-3037000499,3037000499)]
    observed=[]
    for i,(op,a,b) in enumerate(samples):
        src=w/"경계.omni"
        src.write_bytes(ref.source(op,0,a,b).encode())
        images=[w/f"b{i}-{j}.elf" for j in range(2)]
        for binary,image in zip([PARENT,BIN],images):
            execute(binary,"build",src,image,"--rv64")
        assert images[0].read_bytes()==images[1].read_bytes()
        n,reason=oracle(op,a,b)
        answer={0:str(n),3:"E_RV_RANGE",10:"E_ZERO_DIVIDE"}[reason]
        assert independent(images[1].read_bytes()[4096:])[0]==answer
        if reason:
            import subprocess
            saved=[]
            for binary in (PARENT,BIN):
                proc=subprocess.run([binary,"verify-rv64",images[1],src],capture_output=True,timeout=20)
                assert proc.returncode!=0 and not proc.stdout and answer in proc.stderr.decode()
                saved.append((proc.returncode,proc.stderr.decode()))
            assert saved[0]==saved[1],saved
            detail=saved[0][1].replace(str(src),src.name).strip()
            assert detail.startswith("경계.omni:3 [1-2] "+answer),detail
        else:
            assert execute(BIN,"verify-rv64",images[1],src)==answer
            detail=""
        observed.append(dict(op=op,a=str(a),b=str(b),answer=answer,elf=digest(images[1]),detail=detail))
    return observed


def arithmetic():
    records=ref.prior()
    assert ref.header(records)==ref.HEADER.read_bytes()
    rejected=[("/",0,"OP"),("^",0,"OP"),("==",0,"OP"),("",0,"OP"),(" +",0,"OP"),
              ("+",1,"OP"),("-",1,"OP"),("*",1,"OP"),("%",1,"OP"),("<",2,"SIGN"),(">",-1,"SIGN"),("=",10**70,"SIGN")]
    calls=[("주소::정수연산",[wire(op),str(u)]) for op,u in [*ref.CASES,*[(a,b) for a,b,_ in rejected]]]
    answers=[x["value"] for x in many(DEST/"relocation.obc",calls,exe=BIN)]
    assert answers[len(records):]==['실패("E_RV_'+err+'")' for _,_,err in rejected]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp)
        for j,r in enumerate(records):
            assert answers[j]=="성공("+str(r["plan"])+")"
            p=w/"연산.omni"
            p.write_bytes(ref.source(r["op"],r["unsigned"]).encode())
            image=w/f"{j}.bin"
            execute(BIN,"build",p,image,"--rv64")
            raw=image.read_bytes()
            base=w/f"original-{j}.bin"
            execute(PARENT,"build",p,base,"--rv64")
            assert base.read_bytes()==raw
            got=ref.decode(raw)
            assert got=={key:r[key] for key in got}
            r["checks"]=vectors(raw,r)
            value=oracle(r["op"],41,1)[0]
            answer=str(value) if r["op"] in ref.MATH else ("참" if value else "거짓")
            assert execute(BIN,"run-rv64",image)==independent(raw)[0]==answer
            r["answer"]=answer
        detail=integration(w)
    totals=Counter()
    for r in records:
        totals.update(r["checks"]["counts"])
    return dict(compiler=digest(BIN),parent=digest(PARENT),rows=records,integration=detail,
                refused=len(rejected),counts=dict(totals),vectors=sum(totals.values()))


def inherit(fn):
    with patch.multiple(existing,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return existing.inherit(fn)


def checked():
    with patch.multiple(existing,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        results=existing.checked()
    results["arithmetic"]=arithmetic()
    return results


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    if "--smoke" in sys.argv:
        print(arithmetic()["counts"])
    else:
        data=inherit(prev.legacy) if "--legacy" in sys.argv else checked()
        for key,result in data.items():
            path=BASE/(key+".json")
            if "--record" in sys.argv:
                driver.sealed(path,result)
            assert result==read(path)
            print("PASS",key,digest(path))
