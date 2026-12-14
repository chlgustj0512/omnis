"""Check every interval against the prior map, and every execution count against Unicorn."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json,sys,tempfile
from unittest.mock import patch
from random import Random
import check_elf as old
from build_pcmap import ROOT,BASE,DEST,BIN,PARENT,previous,execute,digest
from check_elf import driver,read,SAMPLE,MODES,many,wire
from test_rv64 import uc,independent
from source_fixture import pin

GCD=SAMPLE.with_name("나머지.omni")


def inherit(fn):
    with patch.multiple(old,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def compare():
    return inherit(old.compare)


def detail():
    return inherit(old.detail)


def images():
    return inherit(old.images)


def legacy():
    return inherit(old.legacy)


def cases():
    rng=Random(120)
    inputs=[]
    def add(start,points,result):
        inputs.append((("주소::원문표",[str(start),wire(points)]),result))
    for n in [0,1,2,3,31,65,127,128]:
        for _ in range(6):
            start=4*rng.randrange(40)
            at=start
            pairs=[]
            rows=[]
            for j in range(n):
                end=at+rng.choice([0,0,4,8,12,16])
                key=rng.choice([1,1,2,3,128])
                pairs.extend([end,key])
                if end!=at:
                    if rows and rows[-1][2]==key:
                        rows[-1][1]=end
                    else:
                        rows.append([at,end,key])
                at=end
            add(start,pairs,[k for row in rows for k in row])
    add(0,[4,2,4,1,8,2,8,3,12,1],[0,8,2,8,12,1])
    add(1048572,[1048576,128],[1048572,1048576,128])
    for start,pairs,err in [(-4,[],"BASE"),(1,[],"BASE"),(1048580,[],"BASE"),
                            (0,[4],"PAIR"),(0,[4,1]*129,"PAIR"),(0,[4,0],"ORIGIN"),
                            (0,[4,-1],"ORIGIN"),(0,[0,129],"ORIGIN"),(0,[4,10**40],"ORIGIN"),
                            (0,[1,1],"ADDRESS"),(12,[4,1],"ADDRESS"),(0,[1048580,1],"ADDRESS"),
                            (0,[4,2,0,1],"ADDRESS")]:
        add(start,pairs,"E_RV_"+err)
    checked=[]
    for k in range(0,len(inputs),4):
        queries,answers=zip(*inputs[k:k+4])
        for ans,row in zip(answers,many(DEST/"relocation.obc",queries,exe=BIN),strict=True):
            value=row["value"]
            if isinstance(ans,str):
                assert value=='실패("'+ans+'")'
            else:
                assert value.startswith("성공(") and json.loads(value[3:-1])==ans
            checked.append(value)
    return dict(count=len(checked),refused=sum(type(a)==str for _,a in inputs),digest=sha256(wire(checked).encode()).hexdigest())


def reference(raw):
    visits=Counter()
    create=uc.Uc
    def machine(*args):
        guest=create(*args)
        def trace(engine,pc,size,user):
            visits[pc]+=1
        guest.hook_add(uc.UC_HOOK_CODE,trace)
        return guest
    with patch.object(uc,"Uc",machine):
        result=independent(raw)[0]
    assert visits and all(pc%4==0 and 65536<=pc<65536+len(raw) for pc in visits)
    return result,visits


def ranges(source_map):
    start=source_map["base"]
    end=start+source_map["bytes"]
    expected=[]
    def take(until,kind,fn=None,site=None):
        nonlocal start
        assert start<=until<=end
        if until==start:
            return
        obj=dict(kind=kind,start=start,end=until)
        if fn:
            obj["function"]=fn["name"]
            if "module" in fn:
                obj["module"]=fn["module"]
        if site:
            obj["origin"]={k:v for k,v in site.items() if k!="pc"}
        expected.append(obj)
        start=until
    for f in source_map["functions"]:
        take(f["start"],"startup")
        sites=f["sites"]
        take(sites[0]["pc"] if sites else f["end"],"frame",f)
        for j,s in enumerate(sites):
            take(sites[j+1]["pc"] if j+1<len(sites) else f["end"],"statement",f,s)
    assert start==source_map.get("arithmeticStart",end)
    take(end,"arithmetic")
    return expected


def exercise(p,opts,folder):
    mapping=json.loads(execute(PARENT,"map-rv64",p,*opts))
    assert mapping==json.loads(execute(BIN,"map-rv64",p,*opts))
    elf=folder/"완성.elf"
    flat=folder/"이전.bin"
    for image,tool in [(elf,BIN),(flat,PARENT)]:
        execute(tool,"build",p,image,"--rv64",*opts)
    raw=flat.read_bytes()
    assert raw==elf.read_bytes()[4096:]
    observed=json.loads(execute(BIN,"profile-rv64",elf,p,*opts))
    assert observed==json.loads(execute(BIN,"profile-rv64",flat,p,*opts))
    stats=json.loads(execute(BIN,"verify-rv64",elf,p,*opts,"--stats"))
    assert all(observed[k]==v for k,v in stats.items())
    assert observed["format"]=="omnis-rv-profile/1"
    assert observed["addressRules"]==digest(DEST/"relocation.obc")
    assert observed["sha256"]==digest(flat)==mapping["sha256"]
    assert observed["bytes"]==len(raw) and observed["base"]==65536
    value,visits=reference(raw)
    assert observed["value"]==value
    assert sum(visits.values())==observed["instructions"],(visits.total(),observed["instructions"])
    for actual,expect in zip(observed["ranges"],ranges(mapping),strict=True):
        assert {k:v for k,v in actual.items() if k not in ["unit","instructions"]}==expect,(actual,expect)
        assert actual["instructions"]==sum(visits[x] for x in range(expect["start"],expect["end"],4))
        if expect["kind"] in ("frame","statement"):
            assert isinstance(actual["unit"],int)
    assert sum(r["instructions"] for r in observed["ranges"])==observed["instructions"]
    return dict(name=p.name,flags=opts,source=digest(p),elf=digest(elf),report=observed)


def profiles():
    examples=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        long=w/"긴반복.omni"
        long.write_text("1 function main\n1-1 output integer\n1-2 var n type:integer value:9\n"
                   "1-3 loop mode:times count:2\n"+"".join(
                       f"1-3-{i} set target:n value:n+1\n" for i in range(1,151))+"1-4 return n\n","utf8")
        ids=w/"고정.omni"
        ids.write_bytes(pin(SAMPLE.read_text("utf8"),"pcmap",1,False).encode())
        items=[(SAMPLE,m) for m in MODES]+[(GCD,[]),(GCD,["음수"]),(ids,[]),(long,[])]
        for i,(source,flags) in enumerate(items):
            folder=w/str(i)
            folder.mkdir()
            examples.append(exercise(source,flags,folder))
        assert len(examples[-1]["report"]["ranges"])>150
        assert examples[-1]["report"]["value"]=="309"
        bad=w/"bad.elf"
        raw=(w/"0"/"완성.elf").read_bytes()
        bad.write_bytes(raw[:4096]+bytes(4)+raw[4100:])
        execute(BIN,"profile-rv64",bad,SAMPLE,fail="E_RV_MISMATCH")
        bad.write_bytes(bytes(16)+raw[16:])
        execute(BIN,"profile-rv64",bad,SAMPLE,fail="E_RV_FILE")
        execute(BIN,"profile-rv64",w/"0"/"완성.elf",GCD,fail="E_RV_MISMATCH")
        execute(BIN,"profile-rv64",w/"0"/"완성.elf",SAMPLE,"--exact",fail="E_RV_MISMATCH")
        trap=w/"zero.elf"
        execute(BIN,"build",GCD,trap,"--rv64","잘못된계산")
        execute(BIN,"profile-rv64",trap,GCD,"잘못된계산",fail="E_ZERO_DIVIDE")
        execute(BIN,"profile-rv64",trap,fail="E_ARGUMENT")
    return dict(binary=digest(BIN),rules=cases(),examples=examples,negative=6)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--legacy" in sys.argv:
        data=legacy()
    else:
        data=dict(profiles=profiles(),images=images(),graphs=compare(),branches=detail())
    for name,report in data.items():
        path=BASE/(name+".json")
        if "--record" in sys.argv:
            driver.sealed(path,report)
        assert report==read(path)
        print("PASS",name,digest(path))
