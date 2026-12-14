"""Regress all previous placements and read each short branch from final ELF words."""
from collections import Counter
from pathlib import Path
from random import Random
import json, sys, tempfile
from unittest.mock import patch
from build_branches import ROOT, BIN, PARENT, BASE, DEST, digest, previous, execute
import check_blocks as blocks
from check_blocks import prior, read, driver, many, wire, SAMPLE, segment, independent, MODES


def compare():
    with patch.multiple(blocks,BIN=BIN,PARENT=PARENT,BASE=BASE,DEST=DEST):
        graph=blocks.all_graphs()
        assert graph==dict(read(previous.BASE/"graphs.json"),compiler=digest(BIN),parent=digest(PARENT),
                           image=digest(DEST/"relocation.obc"),source=digest(DEST/"전체주소.omni"))
        return graph


def legacy():
    with patch.multiple(blocks,BIN=BIN,PARENT=PARENT,BASE=BASE,DEST=DEST):
        data=blocks.legacy()
    for key in data:
        old=read(previous.BASE/(key+".json"))
        changed={k:v for k,v in data[key].items() if k in ("compiler","parent","reference","source","image")}
        assert data[key]==dict(old,**changed)
    return data


def conditions():
    rng=Random(118)
    queries=[]
    expected=[]
    def add(n,inputs,answer):
        queries.append(("주소::연결표",[str(n),wire(inputs)]))
        expected.append(answer)
    for count in [0,1,2,4,5,127,128]:
        for j in range(6):
            triples=[]
            functions=[]
            deltas=[]
            for k in range(count):
                pred=rng.randrange(4)
                a=4*rng.randrange(100000)
                b=(4*rng.randrange(262144) if not pred else a+4*rng.randrange(2,1024))
                triples.extend((pred,a,b))
                functions.append([0,0,1,5][pred])
                deltas.append(b-a)
            add(1048576,triples,functions+deltas)
    add(1048576,[0,1048572,0,1,0,4092,2,4,12,3,8,16],[0,0,1,5,-1048572,4092,8,8])
    for args,err in [([4,0,8],"CONDITION"),([-1,0,8],"CONDITION"),([10**50,0,8],"CONDITION"),
                     ([3,16,16],"EMPTY_BRANCH"),([1,8,0],"EMPTY_BRANCH"),([2,0,4],"EMPTY_BRANCH"),
                     ([1,0,4096],"DISTANCE"),([3,0,8192],"ADDRESS"),([0,10,8],"ADDRESS"),
                     ([1,0,11],"ADDRESS"),([0,0],"TRIPLE"),([1,0,12,0],"TRIPLE")]:
        add(8192,args,"E_RV_"+err)
    results=[]
    for j in range(0,len(queries),6):
        batch=queries[j:j+6]
        for out,expect in zip(many(DEST/"relocation.obc",batch,exe=BIN),expected[j:j+6],strict=True):
            v=out["value"]
            if isinstance(expect,str):
                assert v=='실패("'+expect+'")',v
            else:
                assert v.startswith("성공(") and json.loads(v[3:-1])==expect
            results.append(v)
    return dict(tests=len(results),invalid=sum(isinstance(x,str) for x in expected),
                sha=blocks.sha256(wire(results).encode()).hexdigest())


def decode(tool,src,flags,image):
    execute(tool,"build",src,image,"--rv64",*flags)
    raw=segment(image)
    observed,_,_=independent(raw)
    assert observed=="140"
    pages=[]
    branches=[]
    for p in range(0,len(raw),128):
        doc=json.loads(execute(tool,"explain-rv64","--page",1+p//128,src,*flags))
        assert doc["more"]==(p+128<len(raw))
        rows=doc["instructions"]
        assert len(rows)==min(32,(len(raw)-p)//4)
        for j,row in enumerate(rows):
            pc=p+j*4
            word=int.from_bytes(raw[pc:pc+4],"little")
            assert int(row["word"],16)==word and row["pc"]==doc["map"]["base"]+pc
            if word&127!=99:
                assert set(row).isdisjoint({"next","skippedWords","test"})
                continue
            delta=prior.decoded(word)
            assert delta>4 and delta%4==0 and pc+delta<len(raw)
            assert row["target"]==row["pc"]+delta and row["next"]==row["pc"]+4
            assert row["skippedWords"]==delta//4-1
            assert row["test"]=={0:"same",1:"different",5:"atLeast"}[(word>>12)&7]
            assert row["fields"][3:5]==[(word>>15)&31,(word>>20)&31]
            branches.append(row)
        pages.append(p)
    assert len(branches)==doc["counts"]["B"]
    return dict(mode=flags,value=observed,bytes=len(raw),sha=digest(image),pages=len(pages),branches=branches)


def detail():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        records=[decode(BIN,SAMPLE,flags,w/f"{i}.elf") for i,flags in enumerate(MODES)]
        for i,r in enumerate(records):
            assert r["sha"]==read(previous.BASE/"layouts.json")["cases"][i]["sha"]
        stats=Counter(b["test"] for rec in records for b in rec["branches"])
        assert set(stats)=={"same","different","atLeast"}
        return dict(compiler=digest(BIN),previous=digest(PARENT),cases=records,counts=stats,oracle=conditions())


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--legacy" in sys.argv:
        data=legacy()
    else:
        data=dict(graphs=compare(),branches=detail())
    for name,report in data.items():
        path=BASE/(name+".json")
        if "--record" in sys.argv:
            driver.sealed(path,report)
        assert report==read(path)
        print("PASS",name,digest(path),report.get("counts"))
