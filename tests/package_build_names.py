"""Package and re-run the same saved user workflow from an unrelated empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_names import EXAMPLE,ROOT,STAGE,FILES,OUT,ids,digest,ok

NAME="OMNIS_세조명과이름연결_Windows-x64.zip"
DEMO=ROOT/"examples/edit/세조명체험.ps1"

def run_script(folder):
    pkg=folder/"세조명.ons"
    original=digest(pkg)
    done=subprocess.run(["pwsh","-NoProfile","-File",folder/DEMO.name],cwd=folder.parent,capture_output=True,timeout=120)
    assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
    text=done.stdout.decode().splitlines()
    assert len(text)==8 and "연결-권장값을55로변경  [[80, 55, 80], [40, 40, 40]]" in text,text
    assert "고정-권장값을55로변경  [[80, 60, 80], [40, 40, 40]]" in text
    new,=folder.glob("조명결과-*")
    assert original==digest(pkg)
    info=json.loads((OUT/"names.json").read_bytes())["demo"]
    for label,key in (("연결","2-ref"),("고정","2-int-60")):
        assert digest(new/(label+".ons"))==info[key]["sha256"]
        assert digest(new/(label+"-이후.ons"))==info[key]["later"]["sha256"]
    return {"output":text[:-1],"images":{p.name:digest(p) for p in sorted(new.glob("*.obc"))}}

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"names.json").read_bytes())
    assert runtime==data["toolSha256"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"세조명.ons",DEMO]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"세 조명 독립 도구"
        stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"세조명.ons"
        rev=json.loads(pkg.read_bytes())["revision"]
        old,new,site=ids()
        single_process([exe,"impact",pkg,rev,site,"--summary","--read","1"],work)
        for mode,replacement,key in (("ref",new,"2-ref"),("int","60","2-int-60")):
            candidate=work/(key+".ons")
            command="replace-ref" if mode=="ref" else "replace-read-int"
            single_process([exe,command,pkg,rev,candidate,site,"1",old,replacement],work)
            single_process([exe,"verify-read",pkg,rev,candidate,site,"1",old,mode,replacement],work)
            single_process([exe,"verify-read",pkg,rev,candidate,site,"1",old,
                            *(["int","60"] if mode=="ref" else ["ref",new])],work,success=False)
            assert digest(candidate)==data["demo"][key]["sha256"]
            image=work/(key+".obc")
            single_process([exe,"build",candidate,image],work)
            single_process([exe,"check",image],work)
            assert json.loads(ok(exe,"run",image))==data["demo"][key]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_script(stage)
        assert len(preview["images"])==5
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["output"])

if __name__=="__main__": bundle()
