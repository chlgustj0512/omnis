"""Test the archived Windows tool and its reviewed-only client from an empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_paths import EXAMPLE,ROOT,STAGE,FILES,OUT,QUERY,DEST,edit,digest,ok

NAME="OMNIS_게임체력과실행경로_Windows-x64.zip"
DEMO=ROOT/"examples/edit/체력체험.ps1"

def run_demo(stage,info):
    done=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
    text=done.stdout.decode().splitlines()
    assert len(text)==9 and "피격조정  [[100, 25, 80, 80], [100, 60, 80, 80]]" in text and "회복조정  [[100, 40, 90, 90], [100, 60, 90, 90]]" in text,text
    assert "두번째회복  [[100, 40, 80, 90], [100, 60, 80, 90]]" in text
    dest,=stage.glob("체력결과-*")
    for label in ("피격조정","회복조정"):
        assert digest(dest/(label+".ons"))==info[label]["sha256"]
    assert digest(dest/"두번째회복.ons")==digest(OUT/"두번째회복.ons")
    assert digest(stage/"회차별체력.ons")==digest(OUT/"회차별체력.ons")
    return {"output":text[:-1],"images":{p.name:digest(p) for p in sorted(dest.glob("*.obc"))}}

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"paths.json").read_bytes())
    assert runtime==data["toolSha256"]
    info=data["demo"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"게임체력.ons",DEMO,
           ROOT/"tests/회차별체력.omni",OUT/"회차별체력.ons"]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"게임 예제와 독립 도구"; stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"게임체력.ons"
        base=info["revision"]
        query=[exe,"find-reads",pkg,base,*QUERY,*DEST,"--writes"]
        single_process(query,work)
        single_process([*query,"--and"],work,success=False)
        q=json.loads(ok(*query))
        assert q==info["queries"]["all"]
        temp=work/"changes.ons"
        request=[pkg,base,temp,*edit(1,25)]
        denied=work/"denied.ons"
        for args in (edit(1,25,pin_site=False),[*edit(1,25),"--choice","1"],[*edit(1,25)[:-1],"2-9-1-1"]):
            single_process([exe,"edit-members",pkg,base,denied,*args],work,success=False)
            assert not denied.exists()
        single_process([exe,"edit-members",*request],work)
        single_process([exe,"verify-members",*request],work)
        single_process([exe,"verify-members",*request[:-1],"50"],work,success=False)
        assert digest(temp)==info["피격조정"]["sha256"]
        img=work/"game.obc"
        single_process([exe,"build",temp,img],work)
        single_process([exe,"check",img],work)
        single_process([exe,"run",img],work)
        assert json.loads(ok(exe,"run",img))==info["피격조정"]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_demo(stage,info)
        assert len(preview["images"])==4 and digest(pkg)==info["게임체력"]["sha256"]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,"rejected":3,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["output"])

if __name__=="__main__": bundle()
