"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_duty import ROOT,OUT,STAGE,FILES,GIVE,READ,SCREEN,ok,digest,execute
from test_standalone_build import single_process

NAME="OMNIS_작업표와취소사유_Windows-x64.zip"
DEMO=ROOT/"examples/edit/작업책임체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,GIVE,READ,SCREEN]
def run_demo(stage,info):
    prior=set(stage.glob("책임검사-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==13 and "성공(7)" in lines[0] and "저장 공간 부족" in lines[4],lines
    assert "2-2 반환 → 4-3 입력 → 3-3 반환" in lines[1] and lines[1]==lines[5],lines
    assert lines[3].startswith("검사 3") and lines[7].startswith("검사 0")
    assert "겹침 1건, 서로 다른 표 1개" in lines[9] and "구역 종료로 취소된 작업 1건"==lines[10] and lines[11].startswith("검사 3")
    sub,=set(stage.glob("책임검사-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    review=json.loads((OUT/"duty.json").read_bytes())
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
        for name,src in (("give",GIVE),("take",READ),("screen",SCREEN)):
            dest=work/src.with_suffix(".obc").name
            single_process([exe,"build",stage/src.name,dest],work)
            single_process([exe,"check",dest],work)
            products[dest.name]=digest(dest)
            wanted=review["programs"][name]
            cmd=[exe,"audit-tasks",dest,"--require-read","--events"]
            assert single_process(cmd,work,success=not wanted["status"])==wanted["status"]
            result=execute(*cmd);rows=list(map(json.loads,result.stdout.splitlines()))
            assert not result.stderr and result.returncode==wanted["status"]
            assert rows[-1]==dict(wanted["summary"],requireRead=True)
            assert rows[0]["artifactSha256"]==products[dest.name]
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
