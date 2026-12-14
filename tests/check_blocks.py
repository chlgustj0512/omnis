"""Check every retained block and decode the binary independently of the emitter."""
from collections import deque
from hashlib import sha256
import json,re,sys,tempfile
from pathlib import Path
from random import Random
from unittest.mock import patch
import build_blocks as build
from build_blocks import ROOT, BASE, BIN, DEST, SOURCE, PARENT, execute, digest
from check_readback import driver,read
from check_encoding import SAMPLE,MODES,program,segment,independent
from check_batch import many
import check_relocation as prior


def legacy():
    with patch.multiple(prior,BASE=BASE,BIN=BIN,PARENT=PARENT,DEST=DEST,ADDRESS=DEST/"전체주소.omni"):
        layout,native=prior.previous()
        detail=prior.detail()
    assert detail==dict(read(build.parent.BASE/"addresses.json"),compiler=digest(BIN),
                        source=digest(DEST/"전체주소.omni"),image=digest(DEST/"relocation.obc"))
    return dict(layouts=layout,native=native,addresses=detail)


def oracle(base,lengths,roots,links):
    n=len(lengths)
    queue=deque(roots)
    parent=[0]*n
    for r in roots:
        parent[r-1]=r
    while queue:
        r=queue.popleft()
        for dst in links[r-1]:
            if not parent[dst-1]:
                queue.append(dst)
                parent[dst-1]=r
    reached=set(roots)
    for _ in range(n):
        reached.update(v for u in tuple(reached) for v in links[u-1])
    assert reached=={k+1 for k,p in enumerate(parent) if p}
    ends=[]
    for i,size in enumerate(lengths):
        if parent[i]:
            base+=4*size
        ends.append(base)
    return parent+ends


def graph_vectors():
    rng=Random(117061)
    values=[(0,[],[],[]),(0,[0],[1],[[1]]),(8,[0,1,0,2],[2],[[2],[2,3],[1],[4]]),
            (44,[1,3,4,5],[1],[[3],[4],[1],[]]),(1048576,[9999],[],[[]]),
            (0,[1,2,3],[2,1],[[3],[3,3],[3]]),
            (0,[1]*128,[128],[[]]+[[i] for i in range(1,128)])]
    for n in (1,2,4,7,12,19,32):
        for _ in range(20):
            roots=rng.sample(range(1,n+1),rng.randrange(n+1))
            links=[rng.sample(range(1,n+1),rng.randrange(min(4,n)+1)) for j in range(n)]
            lengths=[rng.randrange(31) for j in range(n)]
            values.append((4*rng.randrange(1000),lengths,roots,links))
    tests=[(args,oracle(*args)) for args in values]
    bad=[
        ((-4,[1],[1],[[]]),"E_RV_BASE"),((2,[1],[],[[]]),"E_RV_BASE"),
        ((1048576,[1],[1],[[]]),"E_RV_LIMIT"),((0,[-1],[],[[]]),"E_RV_LENGTH"),
        ((0,[1,1],[1],[[2],[0]]),"E_RV_EDGE"),((0,[1,2],[2],[[3],[]]),"E_RV_EDGE"),
        ((0,[1],[0],[[]]),"E_RV_ROOT"),((0,[1],[2],[[]]),"E_RV_ROOT"),
        ((0,[1],[1,1],[[]]),"E_RV_DUP_ROOT"),((0,[1],[],[]),"E_RV_SHAPE"),
        ((0,[2],[],[[10**45]]),"E_RV_EDGE"),((0,[10**40],[1],[[]]),"E_RV_LIMIT")]
    return tests+bad


def wire(v):
    return json.dumps(v,ensure_ascii=False,separators=(",",":"))


def graphs():
    vector=graph_vectors()
    rows=[("주소::구간표",[wire(x) for x in args]) for args,_ in vector]
    digest_all=sha256()
    for start in range(0,len(rows),8):
        results=many(DEST/"relocation.obc",rows[start:start+8],exe=BIN)
        for (_,want),got in zip(vector[start:start+8],results,strict=True):
            val=got["value"]
            if isinstance(want,str):
                assert val=='실패("'+want+'")',val
            else:
                assert val.startswith("성공(") and json.loads(val[3:-1])==want,val
            digest_all.update(wire(got).encode())
    return dict(total=len(vector),rejected=sum(isinstance(v,str) for _,v in vector),sha=digest_all.hexdigest())


def check_helpers(doc,raw,mode):
    data=doc["helpers"]
    rows=data["rows"]
    m=doc["map"]
    start=data["base"]
    assert start==m["arithmeticStart"] and m["bytes"]==len(raw)
    assert m["sha256"]==sha256(raw).hexdigest()
    assert [x["number"] for x in rows]==list(range(1,len(rows)+1))
    original=(ROOT/"src/seed/rv_exact.inc").read_text("utf8")
    names=re.findall(r"QLABEL\((\w+)\);",original)
    if mode!="--exact-opt":
        names=names[:names.index("intNeg")]
    assert len(names)==len(set(names))
    assert [r["label"] for r in rows]==names
    roots=[x["number"] for x in rows if x["root"]]
    sizes=[x["bytesBefore"] for x in rows]
    assert all(v>=0 and v%4==0 for v in sizes)
    assert sum(sizes)==data["full"]
    links=[x["calls"] for x in rows]
    assert all(len(s)==len(set(s)) and all(1<=k<=len(rows) for k in s) for s in links)
    expected=oracle(start,[v//4 for v in sizes],roots,links)
    assert expected==[x["parent"] for x in rows]+[x["end"] for x in rows]
    assert [x["start"] for x in rows]==[start]+[x["end"] for x in rows[:-1]]
    assert rows[-1]["end"]==m["base"]+len(raw)
    if mode=="--exact":
        assert len(roots)==len(rows)
    else:
        assert m["arithmeticBytes"]==rows[-1]["end"]-start
    # An external jump into the helper area must land on a kept entry.
    # An internal direct jump must target a recorded edge at its start.
    used=[r for r in rows if r["parent"]]
    targets={r["start"]:r for r in used if r["end"]>r["start"]}
    jumps=0
    observed_roots=set()
    for pos in range(0,len(raw),4):
        word=int.from_bytes(raw[pos:pos+4],"little")
        if word&127!=111:
            continue
        pc=m["base"]+pos
        target=pc+prior.decoded(word)
        if target<start:
            continue
        jumps+=1
        assert target in targets,(mode,pc,target)
        label=targets[target]
        if pc<start:
            assert label["root"]
            observed_roots.add(label["number"])
        else:
            owner,=[r for r in used if r["start"]<=pc<r["end"]]
            assert label["number"] in owner["calls"],(owner,label)
    if mode!="--exact":
        assert observed_roots==set(roots)
    return dict(base=start,full=data["full"],bytes=m["base"]+len(raw)-start,
                slots=len(rows),roots=len(roots),kept=len(used),jumps=jumps,
                direct=sorted(observed_roots),rows=rows)


def check_case(folder,name,src,mode,expected):
    new,ref=folder/"current.elf",folder/"old.elf"
    for exe,dst in [(PARENT,ref),(BIN,new)]:
        execute(exe,"build",src,dst,"--rv64",mode)
    assert new.read_bytes()==ref.read_bytes()
    raw=segment(new)
    value,pc,_=independent(raw)
    assert value==expected,(name,mode,value)
    if expected.startswith("E_"):
        execute(BIN,"verify-rv64",new,src,mode,fail=expected)
    else:
        assert execute(BIN,"verify-rv64",new,src,mode)==expected
    doc=json.loads(execute(BIN,"explain-rv64",src,mode))
    assert doc["addressRules"]==digest(DEST/"relocation.obc")
    assert doc["map"]==json.loads(execute(PARENT,"map-rv64",src,mode))
    assert "helpers" not in json.loads(execute(BIN,"explain-rv64","--page",2,src,mode))
    return dict(name=name,mode=mode,sha=digest(new),value=value,end=pc,
                graph=check_helpers(doc,raw,mode))


def all_graphs():
    corpus=[("score",SAMPLE,"140"),("fraction",program("1/3 + 1/6","rational"),"1/2"),
            ("large",program("12345678901234567890 * 10000000000"),"123456789012345678900000000000"),
            ("zero",program("7/0","rational"),"E_ZERO_DIVIDE"),
            ("constant",program("42"),"42"),("signed",program("4-12345"),"-12341"),
            ("remainder",ROOT/"examples/rv64/나머지.omni","21")]
    cases=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        for tool in (PARENT,BIN):
            obj=w/("test-"+tool.parent.name+".obc")
            if obj.exists():
                obj=w/"rebuilt.obc"
            execute(tool,"build",DEST/"전체주소.omni",obj)
            assert digest(obj)==digest(DEST/"relocation.obc")
        assert "helpers" not in json.loads(execute(BIN,"explain-rv64",SAMPLE))
        for name,source,expected in corpus:
            if isinstance(source,str):
                src=w/(name+".omni")
                src.write_bytes(source.encode())
            else:
                src=source
            for flags in MODES[1:]:
                folder=w/(name+flags[0])
                folder.mkdir()
                cases.append(check_case(folder,name,src,*flags,expected))
    return dict(compiler=digest(BIN),parent=digest(PARENT),source=digest(DEST/"전체주소.omni"),
                image=digest(DEST/"relocation.obc"),vectors=graphs(),cases=cases)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    reports=legacy() if "--legacy" in sys.argv else {"graphs":all_graphs()}
    for label,result in reports.items():
        location=BASE/(label+".json")
        if "--record" in sys.argv:
            driver.sealed(location,result)
        assert read(location)==result
        print("PASS",label,digest(location),result.get("vectors"))
