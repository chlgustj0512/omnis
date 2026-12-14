"""Package and re-run the same saved user workflow from an unrelated empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_space import EXAMPLE,ROOT,STAGE,FILES,OUT,request,key,digest,ok

NAME="OMNIS_세경기와동시수정_Windows-x64.zip"
DEMO=ROOT/"examples/edit/세경기체험.ps1"

def run_script(folder):
    pkg=folder/"세경기.ons"
    original=digest(pkg)
    done=subprocess.run(["pwsh","-NoProfile","-File",folder/DEMO.name],cwd=folder.parent,capture_output=True,timeout=120)
    assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
    text=done.stdout.decode().splitlines()
    assert len(text)==7 and "두곳수정  [70, 70, 105]" in text,text
    assert "연습점수를50으로  [70, 50, 105]" in text
    new,=folder.glob("경기결과-*")
    assert original==digest(pkg)
    info=json.loads((OUT/"space.json").read_bytes())["demo"]
    for label in ("연습변경","연습조정"):
        assert digest(new/(label+".ons"))==info[label]["sha256"]
    return {"output":text[:-1],"images":{p.name:digest(p) for p in sorted(new.glob("*.obc"))}}

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"space.json").read_bytes())
    assert runtime==data["toolSha256"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"세경기.ons",DEMO]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"세 경기 독립 도구"
        stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"세경기.ons"
        rev=json.loads(pkg.read_bytes())["revision"]
        candidate=work/"연습변경.ons"
        single_process([exe,"edit-reads",pkg,rev,candidate,*request()],work)
        single_process([exe,"verify-reads",pkg,rev,candidate,*request(short=False)],work)
        wrong=request()
        wrong[4]="71"
        single_process([exe,"verify-reads",pkg,rev,candidate,*wrong],work,success=False)
        assert digest(candidate)==data["demo"]["연습변경"]["sha256"]
        image=work/"scores.obc"
        single_process([exe,"build",candidate,image],work)
        single_process([exe,"check",image],work)
        assert json.loads(ok(exe,"run",image))==data["demo"]["연습변경"]["value"]
        later=work/"연습조정.ons"
        single_process([exe,"patch",candidate,data["demo"]["연습변경"]["revision"],later,key("1-3"),"value","50"],work)
        assert digest(later)==data["demo"]["연습조정"]["sha256"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_script(stage)
        assert len(preview["images"])==3
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["output"])

if __name__=="__main__": bundle()
