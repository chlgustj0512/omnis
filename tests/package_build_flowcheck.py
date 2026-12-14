"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_flowcheck import ROOT,OUT,STAGE,FILES,GIVE,READ,MIX,ok,digest,execute
from test_standalone_build import single_process

NAME="OMNIS_실행전작업표검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/표경로체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,GIVE,READ,MIX]
def run_demo(stage,info):
    prior=set(stage.glob("경로검사-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==7 and "성공(7)" in lines[1] and "저장 공간 부족" in lines[3],lines
    assert "기다리지 않고 종료" in lines[0] and "4-4 기다림" in lines[2]
    assert "두 갈래" in lines[4] and "2-4-1-1" in lines[5] and "2-4-2-1" in lines[5]
    sub,=set(stage.glob("경로검사-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    review=json.loads((OUT/"flow.json").read_bytes())
    assert review["toolSha256"]==runtime
    products={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);stage=work/"작업 확인";stage.mkdir()
        archive=work/NAME
        with ZipFile(archive,"w") as z:
            for f in filelist:
                z.writestr(ZipInfo(f.name,(2026,12,12,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and len(set(z.namelist()))==len(filelist)
            for f in filelist:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        for name in ("generator","contracts"):
            dst=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),dst],work)
            assert digest(dst)==runtime[dst.name]
        for name,src in (("give",GIVE),("take",READ),("mixed",MIX)):
            dest=work/src.with_suffix(".obc").name
            single_process([exe,"build",stage/src.name,dest],work)
            single_process([exe,"check",dest],work)
            products[dest.name]=digest(dest)
            cmd=[exe,"check-tasks",dest]
            single_process(cmd,work)
            result=json.loads(ok(*cmd))
            row,=result["sites"]
            assert row["status"]=={"give":"drop","take":"wait","mixed":"mixed"}[name]
            assert result["artifactSha256"]==products[dest.name]
            reviewed=work/(name+"-checked.obc")
            single_process([exe,"build",stage/src.name,reviewed,"--review-tasks"],work)
            assert digest(reviewed)==digest(dest)
            strict=work/(name+"-strict.obc")
            single_process([exe,"build",stage/src.name,strict,"--reject-dropped"],work,success=name!="give")
            assert strict.exists()==(name!="give")
            if name!="mixed":
                single_process([exe,"audit-tasks",dest,"--responsibility"],work)
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
