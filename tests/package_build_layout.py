"""Ship the exact tested five files and check an extracted copy without the developer PATH."""
import argparse
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo

from test_standalone_build import FILES, ROOT, STAGE, digest, single_process, execute
from test_build_layout import EXAMPLE, STAMPED, PACKAGE, OUT, ok, rejected

ARCHIVE="OMNIS_문장위치_Windows-x64.zip"

def bundle(out):
    data=json.loads((out/"locations.json").read_bytes())
    runtime={n:digest(STAGE/n) for n in FILES}
    assert runtime==data["toolSha256"]
    sources=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
             ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,STAMPED,PACKAGE]
    dest=out/ARCHIVE
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/ARCHIVE
        with ZipFile(target,"w") as z:
            for src in sources:
                info=ZipInfo(src.name,(2026,12,12,0,0,0))
                z.writestr(info,src.read_bytes(),compress_type=ZIP_DEFLATED)
        tools=work/"배포 도구"
        tools.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(sources)
            for src in sources:
                content=z.read(src.name)
                assert content==src.read_bytes()
                (tools/src.name).write_bytes(content)
        exe=tools/FILES[0]
        source=tools/EXAMPLE.name
        row=json.loads(ok(exe,"locate",source,"1-2","1","--expect-sha256",digest(source)))
        first,parent=row["statements"]
        assert first["parent"]["numberAt"]==parent["numberAt"] and first["line"]==1 and parent["line"]==4
        oid=data["identity"]["id"]
        pkg=tools/PACKAGE.name
        step=json.loads(ok(exe,"locate",pkg,oid))
        assert step["statements"][0]==data["identity"]["decoded"]
        before=pkg.read_bytes()
        next_pkg=work/"후보.ons"
        ok(exe,"patch",pkg,step["revision"],next_pkg,oid,"value","더하기(left:20,right:23)")
        rejected("E_REVISION",exe,"locate",next_pkg,oid,"--expect-sha256",digest(pkg))
        assert before==pkg.read_bytes()
        runs={}
        for path,n in ((source,42),(pkg,42),(next_pkg,43)):
            output=work/(path.stem+".obc")
            single_process([exe,"build",path,output],work)
            proc=execute(exe,"run",output,cwd=work)
            assert proc.returncode==0 and proc.stdout.strip()==str(n).encode()
            runs[path.name]={"value":n,"sha256":digest(output)}
        for name in ("generator","contracts"):
            output=work/(name+".obc")
            single_process([exe,"build",tools/(name+".omni"),output],work)
            assert digest(output)==runtime[output.name]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,
             "files":{p.name:digest(p) for p in sources},"toolSha256":runtime,"runs":runs,
             "lookup":row,"recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (out/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    bundle(p.parse_args().out)
