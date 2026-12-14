"""Differential test of the Omnis witness library against independent finite set algebra."""
from itertools import product,combinations
from random import Random
from tempfile import TemporaryDirectory
from pathlib import Path
from hashlib import sha256
import json,sys
from trial_route import ROOT,OUT,EXE,digest,seal,read
from native_echo import run,rows_args

SMALL=ROOT/"src/bootstrap/구별입력.omni"
PART=ROOT/"src/stdlib/evidence/갈림.omni"
SOURCE=OUT/"갈림.omni"
LIB=OUT/"갈림.obc"

def compile_library(record):
    data=SMALL.read_bytes().rstrip()+b"\n\n"+PART.read_bytes()
    if record and not SOURCE.exists():SOURCE.write_bytes(data)
    assert SOURCE.read_bytes()==data
    with TemporaryDirectory(dir=ROOT/"tmp") as name:
        target=Path(name)/"갈림.obc"
        run("build",SOURCE,target)
        if record and not LIB.exists():LIB.write_bytes(target.read_bytes())
        assert digest(target)==digest(LIB)

def pairs(row):
    return {(i,j) for i,j in combinations(range(len(row)),2) if row[i]!=row[j]}

def reference(rows):
    if not 1<=len(rows)<=128:return '실패("E_PAIR_ROWS")'
    if not 2<=len(rows[0])<=16 or any(len(row)!=len(rows[0]) for row in rows):return '실패("E_PAIR_WIDTH")'
    masks=list(map(pairs,rows))
    full=set.union(*masks)
    def cover(subset):
        return set().union(*(masks[k-1] for k in subset))
    indexes=list(range(1,len(rows)+1))
    if len(rows)<=10 and len(rows[0])<=10:
        keep=next(list(p) for n in range(len(rows)+1) for p in combinations(indexes,n) if cover(p)==full)
    else:
        keep=indexes.copy()
        for k in indexes[::-1]:
            temp=[j for j in keep if j!=k]
            if cover(temp)==full:keep=temp
    assert cover(keep)==full and all(cover(set(keep)-{k})!=full for k in keep)
    return f"성공({keep})"

def trials():
    # All labelled 3 x 3 binary tables, including duplicate rows and all-equal outputs.
    for values in product(range(2),repeat=9):
        yield "binary",[list(values[i:i+3]) for i in range(0,9,3)]
    rnd=Random(781460)
    for n in range(92):
        h=1+n%10;w=2+n%9
        yield "small",[[rnd.randrange(1+j%4) for _ in range(w)]for j in range(h)]
    for n in range(63):
        h=1+n%19;w=11+n%6
        yield "wide",[[rnd.randrange(-3,2) for _ in range(w)]for j in range(h)]
    for n in range(34):
        h=11+n;w=2+n%9
        yield "long",[[rnd.randrange(1+(j%4)) for _ in range(w)]for j in range(h)]
    a=[[0,1,1],[0,0,1],[0,1,2]]
    yield "minimum",a
    yield "notMinimum",a+[[0,0,0]]*8
    yield "maximal",[[int(i==j) for j in range(16)]for i in range(128)]
    yield "maximal",[[i*16+j for j in range(16)] for i in range(128)]
    yield "maximal",[[0]*16 for i in range(128)]
    for i in (0,63,64,119):
        # Only one pair requires the second observation.
        x,y=list(combinations(range(16),2))[i]
        row=list(range(16));row[y]=x
        yield "edges",[row,[int(j==x) for j in range(16)]]
    yield "exactInteger",[[0,1,1],[10**40,10**40,10**40+1]]
    for m in [[],[[]],[[1]],[[1,2],[3]],[[1,2]]*128+[[2]],[[0]*17],[[1,2]]*127+[[1]]]:
        yield "rejected",m

def test(record=False):
    compile_library(record)
    counts={};actual=[];batches=[];group=[]
    examples={}
    for i,(key,matrix) in enumerate(trials()):
        arg=json.dumps(matrix,separators=(",",":"))
        expected=reference(matrix)
        if key in ("minimum","notMinimum"):examples[key]=expected
        counts[key]=counts.get(key,0)+1
        if len(group)>=18 or sum(len(row[1][0]) for row in group)+len(arg)>9500 or len(arg)>1000:
            if group:batches.append(group)
            group=[]
        group.append(("갈림::찾기" if i%2 else "갈림::witnesses",[arg],expected))
    if group:batches.append(group)
    for batch in batches:
        cases=[(name,args) for name,args,_ in batch]
        document=json.loads(run("run-many",LIB,*rows_args(cases)))
        assert document["imageSha256"]==digest(LIB)
        for x,(entry,args,want) in zip(document["results"],batch,strict=True):
            assert x["entry"]==entry and x["args"]==args
            assert x["value"]==want,(len(actual),x["value"],want)
            actual.append(x["value"])
    assert examples==dict(minimum="성공([3])",notMinimum="성공([1, 2])")
    for fn in ("갈림::찾기","갈림::witnesses"):
        for mat in ([[1,2],[1,2]],[[0,1,1],[0,0,1],[0,1,2]]+[[0]*3]*8):
            args=(fn,"--arg",json.dumps(mat,separators=(",",":")))
            assert run("run",SOURCE,*args).decode().strip()==run("run",LIB,*args).decode().strip()==reference(mat)
    return dict(compiler=digest(EXE),source=digest(SOURCE),library=digest(LIB),counts=counts,
        tests=len(actual),counterexample=examples,answers=sha256(json.dumps(actual).encode()).hexdigest())

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    proof=OUT/"witness.json"
    doc=test(record)
    if record and not proof.exists():seal(proof,doc)
    assert read(proof)==doc
    print("PASS",doc)
