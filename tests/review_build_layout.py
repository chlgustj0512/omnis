"""Interleave equivalent Windows builds. Keep the old release and full UTF-8 path as controls."""
import argparse
import json
from pathlib import Path
from statistics import median
import tempfile
from zipfile import ZipFile

from review_fold_file import sample
from test_standalone_build import EXE, FILES, ROOT, STAGE, digest, execute
from test_source_layout import EXAMPLE

OUT=ROOT/"output/build-layout-0.23"
ARCHIVE=ROOT/"output/operator-referrers-0.23/OMNIS_센서편집_Windows-x64.zip"

def controls(work):
    previous=work/"previous"
    previous.mkdir()
    with ZipFile(ARCHIVE) as z:
        for name in FILES:
            (previous/name).write_bytes(z.read(name))
    # Same front end and interface. Replace only the verified-input loop with
    # the general file reader that validates UTF-8 and constructs every scalar.
    source=(STAGE/"contracts.omni").read_text(encoding="utf8")
    prefix,marker,_=source.partition("\n527-4 ")
    assert marker and "527-3 출력 결과<판독상태,원문오류>" in prefix
    full=work/"full.omni"
    full.write_bytes((prefix+"\n527-4 반환 읽기(state:state,part:part)\n").encode())
    checker=full.with_suffix(".obc")
    p=execute(EXE,"build",full,checker)
    assert not p.returncode,p.stderr.decode()
    return {"previous":(previous/FILES[0],[]),"full":(STAGE/FILES[0],["--checker",checker]),
            "verified":(STAGE/FILES[0],[])}

def benchmark(work):
    versions=controls(work)
    result={"previousArchive":digest(ARCHIVE),"toolSha256":{n:digest(STAGE/n) for n in FILES},
            "fullCheckerSha256":digest(versions["full"][1][-1]),"inputs":{}}
    for src in [EXAMPLE,STAGE/"contracts.omni",STAGE/"generator.omni"]:
        series={k:[] for k in versions}
        control=work/(src.stem+"-reference.obc")
        p=execute(EXE,"build",src,control)
        assert not p.returncode,p.stderr.decode()
        names=list(versions)
        for i in range(6):
            order=names[i%3:]+names[:i%3]
            if i>=3: order.reverse()
            for name in order:
                exe,flags=versions[name]
                dest=work/f"{src.stem}-{name}-{i}.obc"
                status,stdout,stderr,counters=sample([exe,"build",src,dest,*flags])
                assert status==0 and not stderr and dest.read_bytes()==control.read_bytes(),(name,src,stderr[-400:])
                assert json.loads(stdout)["bytes"]==dest.stat().st_size
                series[name].append(counters)
        item={"sourceBytes":src.stat().st_size,"sourceSha256":digest(src),"runs":series,
              "obcSha256":digest(control),"obcBytes":control.stat().st_size,
              "median":{name:{k:round(median(row[k] for row in rows),3) for k in ("ms","peakWorkingSet")}
                        for name,rows in series.items()}}
        result["inputs"][src.name]=item
        print(src.name,item["median"],flush=True)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    out=parser.parse_args().out
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        data=benchmark(Path(tmp))
    (out/"timing.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
