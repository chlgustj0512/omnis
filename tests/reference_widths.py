"""Capture every fixed-width policy from the preceding emitter's raw words."""
from pathlib import Path
from hashlib import sha256
import struct,tempfile,sys
from build_arithmetic import ROOT,BASE as OLD,execute,digest
from reference_arithmetic import fingerprint

PARENT=OLD/"omnis.exe"
PROOF="9f4c5bcd6df325e62f2d69cf689bbebe7c79d749720e9727c6afcf7b849f9d4e"
HEADER=ROOT/"src/targets/widths/width_signatures.inc"
OPS="+-*"
KEYS=[(op,u,low) for op in OPS for u in range(2) for low in range(2)]
WIDTHS=[(w,u,m) for w in range(1,65) for u in range(2) for m in range(3+u)]
VARIANTS=[(op,u,mode) for op in OPS for u in range(2) for mode in range(3)]


def expr(t,op,mode,a=0,b=0):
    if mode==1:
        return f"{t}.of({a}) {op} ({b})"
    method=('wrap' if mode==0 else 'saturate')+'_'+['add','sub','mul'][OPS.index(op)]
    return f"{t}.{method}({a},{b})"


def ty(w,u):
    return ('unsigned' if u else 'signed')+f'<{w}>'


def bundle(w):
    # Force reachability. Each routine starts with an empty operand stack.
    rows=[]
    for i,(op,u,m) in enumerate(VARIANTS,1):
        t=ty(w,u)
        result=f"result<{t},text>" if m==1 else t
        rows.append(f"{i} function op{i}\n{i}-1 output {result}\n{i}-2 return "+expr(t,op,m))
    k=len(rows)+1
    rows.append(f"{k} function main\n{k}-1 output integer")
    for i,(_,_,m) in enumerate(VARIANTS,1):
        n=f"{k}-{i+1}"
        if m==1:
            rows.append(f"{n} 대조 값:op{i}()\n{n}-1 경우 패턴:성공(v)\n{n}-2 경우 패턴:실패(e)\n{n}-2-1 return {i}")
        else:
            rows.append(f"{n} const a{i} value:op{i}()")
    rows.append(f"{k}-{k+1} return 0")
    return '\n'.join(rows)+'\n'


def fields(word):
    op,rd,fn,a,b=word&127,word>>7&31,word>>12&7,word>>15&31,word>>20&31
    if op==51:
        return [op,rd,fn,a,b,word>>25]
    if op==19:
        return [op,rd,fn,a,0,word>>20]
    if op==35:
        # The stack displacement belongs to the surrounding function.
        assert fn==3 and a==2 and b==12 and rd%8==0
        return [op,0,3,2,12,0]
    assert word==0x00060463
    return [99,0,0,12,0,8]


def sections(raw):
    words=[x[0] for x in struct.iter_unpack('<I',raw)]
    indices=[i+2 for i in range(len(words)-1) if words[i:i+2]==[0x000e0293,0x000e8313]]
    assert len(indices)==len(VARIANTS),indices
    for start,(op,u,m) in zip(indices,VARIANTS,strict=True):
        end=words.index(0x00028e13,start)
        mid=next(i for i in range(start,end) if (words[i]>>7)&31==5 and words[i]&127==19)
        left=sum((fields(x) for x in words[start:mid]),[])
        right=sum((fields(x) for x in words[mid:end]),[])
        assert left and right and len(left)<=36 and len(right)<=84
        assert (right[-6]==35)==(m==1)
        yield (op,u,int(m==0)),(u,3 if m==2 and u and op=='*' else m),left,right,start*4,mid*4,end*4


def collect(compiler=PARENT,widths=range(1,65),visit=None):
    assert digest(OLD/"verification.json")==PROOF
    assert digest(PARENT)=="96282f3754f180db5d7053c40e29b5b1c0282cd4fd989c3ab2256ebc9f936860"
    pairs,policies,images={},{},{}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as home:
        src=Path(home)/"고정폭.omni"
        for w in widths:
            src.write_bytes(bundle(w).encode())
            dest=Path(home)/f"{w}.bin"
            execute(compiler,"build",src,dest,"--rv64")
            raw=dest.read_bytes()
            images[str(w)]=digest(dest)
            for key,policy,l,r,begin,mid,end in sections(raw):
                assert pairs.setdefault(key,l)==l
                assert policies.setdefault((w,*policy),r)==r
                if visit:
                    visit(w,raw,key,policy,begin,mid,end)
    assert set(pairs)==set(KEYS) and len(policies)==len(widths)*7
    return pairs,policies,images


def header(data):
    p,q,_=data
    assert set(q)==set(WIDTHS)
    hashes=[fingerprint(p[k]) for k in KEYS]+[fingerprint(q[k]) for k in WIDTHS]
    return ('/* Prior machine code, 12 pairs then seven policies per width. */\n'+
            ''.join('    {'+','.join(map(str,bytes.fromhex(h)))+'},\n' for h in hashes)).encode()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if "--sample" in sys.argv:
        a,b,c=collect(widths=[1,8,64])
        print(a,b[1,0,2],b[64,1,3])
    else:
        data=header(collect())
        if "--freeze" in sys.argv:
            with HEADER.open("xb") as file:
                file.write(data)
        assert HEADER.read_bytes()==data
        print(digest(HEADER))
