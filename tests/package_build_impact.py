"""Package and re-run the same saved user workflow from an unrelated empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_impact import EXAMPLE,ROOT,STAGE,FILES,OUT,uid,digest,ok

NAME="OMNIS_입장권과변경범위_Windows-x64.zip"
DEMO=ROOT/"examples/edit/입장권체험.ps1"

def run_script(folder):
    pkg=folder/"입장권.ons"
    original=digest(pkg)
    done=subprocess.run(["pwsh","-NoProfile","-File",folder/DEMO.name],cwd=folder.parent,capture_output=True,timeout=120)
    assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
    text=done.stdout.decode().splitlines()
    assert "정가 → 입장권 → 주문 → 주함수" in text[1],text
    assert "연결한 표  [10000, 7000, 10000]" in text and "고정한 표  [10000, 8000, 10000]" in text
    new,=folder.glob("입장권결과-*")
    assert original==digest(pkg)
    for label in ("한장할인","한장고정","정가변경"):
        assert digest(new/(label+".ons"))==digest(OUT/(label+".ons"))
    return {"output":text[:-1],"images":{p.name:digest(p) for p in sorted(new.glob("*.obc"))}}

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"impact.json").read_bytes())
    assert runtime==data["toolSha256"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"입장권.ons",DEMO]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"입장권 독립 도구"
        stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"입장권.ons"
        rev=json.loads(pkg.read_bytes())["revision"]
        single_process([exe,"impact",pkg,rev,uid("3-5"),"--summary","--read","1"],work)
        single_process([exe,"impact",pkg,rev,uid("3-2"),"--why",uid("1")],work)
        for label,cmd in (("한장할인",["replace-ref",uid("3-5"),"1",uid("3-2"),uid("3-3")]),
                          ("한장고정",["replace-read-int",uid("3-5"),"1",uid("3-2"),"8000"]),
                          ("정가변경",["patch",uid("3-2"),"value","8000"])):
            candidate=work/(label+".ons")
            single_process([exe,cmd[0],pkg,rev,candidate,*cmd[1:]],work)
            assert candidate.read_bytes()==(OUT/candidate.name).read_bytes()
            image=work/(label+".obc")
            single_process([exe,"build",candidate,image],work)
            single_process([exe,"check",image],work)
            assert json.loads(ok(exe,"run",image))==data["demo"]["runs"][label]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_script(stage)
        assert len(preview["images"])==8
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["output"])

if __name__=="__main__": bundle()
