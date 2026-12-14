"""Package only tested artifacts. Run the extracted compiler without PATH or child build processes."""
import argparse
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo

from test_standalone_build import single_process,execute
from test_build_types import EXPECTED,OUT,FILES,ROOT,EXAMPLE,STAGE,digest,ok,rejected

ARCHIVE="OMNIS_자료형과두좌표_Windows-x64.zip"

def bundle(out):
    data=json.loads((out/"types.json").read_bytes())
    runtime={n:digest(STAGE/n) for n in FILES}
    assert runtime==data["toolSha256"]
    dest=out/ARCHIVE
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,out/"두좌표.ons"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/ARCHIVE
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"독립 도구"
        stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        source=stage/EXAMPLE.name
        pkg=stage/"두좌표.ons"
        original=pkg.read_bytes()
        full=json.loads(ok(exe,"locate",source,"--type","1-1","1-4","2-1","3-1","1-5"))
        assert full["statements"]==data["example"]["source"]
        uid=data["example"]["editedId"]
        ids=[r["id"] for r in data["example"]["before"]["statements"]]
        brief=json.loads(ok(exe,"locate",pkg,"--type",*ids))
        assert brief==data["example"]["before"]
        candidate=work/"후보.ons"
        single_process([exe,"patch",pkg,brief["revision"],candidate,uid,"name","화면위치"],work)
        assert pkg.read_bytes()==original and candidate.read_bytes()==(out/"화면위치.ons").read_bytes()
        rejected("E_REVISION",exe,"locate",candidate,"--type",*ids,"--expect-sha256",digest(pkg))
        assert json.loads(ok(exe,"locate",candidate,"--type",*ids))==data["example"]["after"]
        runs={}
        for file in (source,pkg,candidate):
            answer=EXPECTED
            image=work/(file.name+".obc")
            single_process([exe,"build",file,image],work)
            single_process([exe,"check",image],work)
            result=execute(exe,"run",image,cwd=work)
            assert not result.returncode and result.stdout.decode().strip()==answer
            runs[file.name]={"output":answer,"sha256":digest(image)}
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"runs":runs,"types":brief,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (out/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    bundle(p.parse_args().out)
