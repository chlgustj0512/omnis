"""Check Omnis materialization against bit slicing and execute real compiled constants."""
from collections import Counter
from hashlib import sha256
from random import Random
from pathlib import Path
import sys, json, tempfile
from unittest.mock import patch
import check_pcmap as prev
from build_constants import ROOT,BASE,BIN,PARENT,DEST,previous,execute,digest
from check_pcmap import SAMPLE, read, driver, many, wire, independent
from test_rv64 import program


def inherit(fn):
    with patch.multiple(prev,BIN=BIN,PARENT=PARENT,BASE=BASE,DEST=DEST,previous=previous):
        return fn()


def expected(n):
    chunks=[]
    while True:
        chunks.append(n&2047)
        n>>=11
        if not n:
            break
    result=[0,chunks.pop()]
    for x in reversed(chunks):
        result.extend([1,11])
        if x:
            result.extend([0,x])
    return result


def vectors():
    rng=Random(121)
    ns=sorted({v for k in range(65) for v in ((1<<k)-1,1<<k,(1<<k)+1) if v<1<<64}
              | {rng.getrandbits(64) for i in range(128)}
              | {0,2047,2048,2049,65536,4194305,0x0123456789abcdef,0xffffffffffffffff}
              | {sum(1<<(11*j) for j in range(1,depth+1)) for depth in range(1,6)})
    ns.extend([-1,-(1<<63),1<<64,(1<<64)+1,10**96])
    results=[]
    hist=Counter()
    for i in range(0,len(ns),32):
        part=ns[i:i+32]
        batch=many(DEST/"relocation.obc",[("주소::상수명령",[str(n)]) for n in part],exe=BIN)
        for n,row in zip(part,batch,strict=True):
            val=row["value"]
            if 0<=n<1<<64:
                assert val.startswith("성공(") and val.endswith(")")
                code=json.loads(val[3:-1])
                assert code==expected(n)
                hist[str(len(code)//2)]+=1
            else:
                assert val=='실패("E_RV_CONSTANT")'
            results.append([str(n),val])
    assert set(hist)==set(map(str,range(1,12)))
    return dict(count=len(results),refused=5,histogram=dict(hist),sha=sha256(wire(results).encode()).hexdigest())


def native():
    samples=[0,1,2047,2048,2049,4096,4194305,(1<<44)+1,1<<55,(1<<63)-1,1<<63,(1<<64)-1,0x0123456789abcdef]
    out=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        for j,n in enumerate(samples):
            p=w/"literal.omni"
            text=f"0b{n:064b}"
            p.write_bytes(program(text,"bits<64>").encode())
            elf=w/f"{j}.elf"
            ref=w/f"{j}.bin"
            execute(BIN,"build",p,elf,"--rv64")
            execute(PARENT,"build",p,ref,"--rv64")
            raw=ref.read_bytes()
            assert raw==elf.read_bytes()[4096:]
            assert independent(raw)[0]==execute(BIN,"verify-rv64",elf,p)==text
            plan=expected(n)
            # Independently encode the actual instruction subsequence.
            # The first operand is x0. The operand stack starts at x28.
            steps=[]
            for k in range(0,len(plan),2):
                op,imm=plan[k:k+2]
                encoded=(imm<<20)|((28 if k else 0)<<15)|(op<<12)|(28<<7)|19
                steps.append(encoded.to_bytes(4,"little"))
            bytecode=b"".join(steps)
            offset=raw.index(bytecode)
            assert offset%4==0
            out.append(dict(value=str(n),plan=plan,words=[s[::-1].hex() for s in steps],offset=offset,elf=digest(elf)))
        p=w/"충돌.omni"
        items=[0,256,512,0,256,512,0,256,512]
        p.write_bytes(("1 function main\n1-1 output integer\n1-2 var n type:integer value:0\n"+"".join(
            f"1-{3+j} set target:n value:n+{x}\n" for j,x in enumerate(items))+"1-12 return n\n").encode())
        execute(BIN,"build",p,w/"cache.bin","--rv64")
        execute(PARENT,"build",p,w/"ref.bin","--rv64")
        cached=(w/"cache.bin").read_bytes()
        assert cached==(w/"ref.bin").read_bytes()
        assert independent(cached)[0]==execute(BIN,"run-rv64",w/"cache.bin")==str(sum(items))
    return dict(compiler=digest(BIN),reference=digest(PARENT),vectors=vectors(),examples=out,
                collisions=sha256(cached).hexdigest(),sum=sum(items))


def checked():
    reports=dict(constants=native())
    for key,fn in [("profiles",prev.profiles),("images",prev.images),("graphs",prev.compare),("branches",prev.detail)]:
        reports[key]=inherit(fn)
    return reports


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    if "--smoke" in sys.argv:
        print(native()["vectors"])
    else:
        data=inherit(prev.legacy) if "--legacy" in sys.argv else checked()
        for key,result in data.items():
            file=BASE/(key+".json")
            if "--record" in sys.argv:
                driver.sealed(file,result)
            assert result==read(file)
            print("PASS",key,digest(file))
