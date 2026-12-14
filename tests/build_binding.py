"""Build an additive Omnis package revision. Keep the archived reader source byte-for-byte."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,json
from source_fixture import pin
from cost_approval import cmd,OLD
from trial_draft import BIN,ROOT,read,digest,seal
import test_amount as earlier

OUT=ROOT/"output/binding-0.23"
SOURCES=[*earlier.t.MODULES,ROOT/"src/tools/글자구간.omni",ROOT/"src/tools/항목관계.omni"]
PKG=OUT/"항목대조.ons"
IMG=OUT/"항목대조.obc"
ANCHOR="8-10-1-2-1-1-3-2-1"
def generate():
    for index,p in zip([0,1,2,4,5],SOURCES,strict=True):
        text=p.read_text("utf8")
        if index==2:
            row,=[s for s in text.splitlines() if s.startswith(ANCHOR+" 조건 값:포함어(")]
            assert row.endswith("=거짓")
            text=text.replace(row,row+" 그리고 아님 구성항목(원문:원문,기존:인용)")
            other="8-17 조건 값:명령!=1"
            assert text.count(other)==1
            text=text.replace(other,other+" 또는 아님 표지확인(원문:원문,기존:기존)")
        yield p.name,pin(text,"omnis-amount-read",index,not index).encode()

def build(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="항목 구성 ") as d:
        work=Path(d)
        sources=[]
        for name,b in generate():
            p=work/name
            p.write_bytes(b)
            sources.append(p)
        for tool,label in ((OLD,"prev"),(BIN,"now")):
            folder=work/label
            folder.mkdir()
            cmd(tool,"pack",folder/PKG.name,*sources)
            cmd(tool,"build",folder/PKG.name,folder/IMG.name)
            cmd(tool,"build",SOURCES[3],folder/"글자구간.obc")
        prior=read(earlier.PACKAGE)
        fresh=read(folder/PKG.name)
        assert prior["packageId"]==fresh["packageId"] and prior["revision"]!=fresh["revision"]
        nodes={n["id"]:n for n in fresh["nodes"]}
        assert len(nodes)==len(fresh["nodes"])
        changed=[n["id"] for n in prior["nodes"] if n!=nodes[n["id"]]]
        oldLine,=[line for line in sources[2].read_text("utf8").splitlines() if line.startswith(ANCHOR+" ")]
        second,=[s for s in sources[2].read_text("utf8").splitlines() if s.startswith("8-17 ")]
        assert len(changed)==2 and set(changed)=={v.split('@id:"')[1].strip('"') for v in (oldLine,second)},changed
        assert [i for i in fresh["roots"] if i in prior["roots"]]==prior["roots"]
        files={}
        if record:OUT.mkdir(exist_ok=True)
        def emit(p,relative):
            path=OUT/relative
            if record and not path.exists():
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(p.read_bytes())
            assert digest(path)==digest(p)
            files[relative]=digest(p)
        for p in sources:emit(p,"source/"+p.name)
        for name in [IMG.name,PKG.name,"글자구간.obc"]:
            assert digest(work/"prev"/name)==digest(folder/name)
            emit(folder/name,name)
        recorddata=dict(packageId=fresh["packageId"],oldRevision=prior["revision"],revision=fresh["revision"],
           priorNodes=len(prior["nodes"]),nodes=len(nodes),changed=changed,anchors=[ANCHOR,"8-17"],files=files,
           oldHost=digest(OLD),host=digest(BIN),prior=digest(earlier.PACKAGE))
        path=OUT/"build.json"
        if record and not path.exists():seal(path,recorddata)
        assert read(path)==recorddata
        return recorddata

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    r=build("--record" in sys.argv)
    print("PASS",r["priorNodes"],r["nodes"],r["files"][IMG.name])
