"""Rebuild the contracts with only the bundle, then verify real task identities."""
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_transfer import *
from test_transfer_contract import RULE
import subprocess

NAME="OMNIS_반복과작업표_Windows-x64.zip"
SCRIPT=ROOT/"examples/edit/표자리체험.ps1"
SWAP=ROOT/"tests/표자리.omni"
WAIT=ROOT/"tests/반복후확인.omni"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",SCRIPT,SWAP,WAIT,RULE]

def demo(stage):
    exe=stage/FILES[0];results={}
    for n in (0,1,2,127,128,129):
        folders=set(stage.glob("표자리-*"))
        p=subprocess.run(["pwsh","-NoProfile","-File",stage/SCRIPT.name,"-횟수",str(n)],
                         cwd=stage.parent,capture_output=True,timeout=90)
        assert p.returncode==0 and not p.stderr,(p.stdout.decode(),p.stderr.decode())
        lines=p.stdout.decode().splitlines()
        folder,=set(stage.glob("표자리-*"))-folders
        assert len(lines)==5+(n==129) and f"성공({3+n%2})" in lines[1]
        assert "기다림 확인" in lines[-3] and "판정 보류" in lines[-2]
        for tag in ("교환","복사","계산"):
            b=folder/(tag+".obc")
            flow=json.loads(ok(exe,"check-tasks",b))
            log=parsed(ok(exe,"audit-tasks",b,"--events","--responsibility"),b)
            rows=combine(log,flow)
            if tag=="교환":
                assert [s["readTickets"] for s in rows]==[1-n%2,n%2]
                assert labels(flow)==(["mixed","mixed"] if n==129 else ["drop","wait"] if n%2 else ["mixed","drop"])
                assert flow.get("copyRounds",0)==(n if 2<=n<=128 else 0)
            else:
                assert labels(flow)==(["wait"] if tag=="복사" else ["review"]) and rows[0]["readTickets"]==1
        results[str(n)]=dict(preview=lines,files={f.name:digest(f) for f in folder.iterdir()})
    return results

def inspect_archive(w,archive):
    stage=w/"압축 해제 검사";stage.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))==len(gallery())
        for f in gallery():
            assert z.read(f.name)==f.read_bytes()
            (stage/f.name).write_bytes(z.read(f.name))
    exe=stage/FILES[0]
    def once(*args):single_process([exe,*args],w)
    for name in ("generator","contracts"):
        b=w/(name+".obc");once("build",stage/(name+".omni"),b)
        assert digest(b)==digest(stage/b.name)
    for src in (WAIT,SWAP):
        b=w/(src.stem+".obc")
        once("build",stage/src.name,b,"--review-tasks")
        once("check-tasks",b);once("run",b);once("audit-tasks",b,"--events","--responsibility")
    outputs=demo(stage)
    assert all(digest(stage/f.name)==digest(f) for f in gallery())
    return outputs

def bundle():
    rel.setup()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);archive=w/NAME
        with ZipFile(archive,"w") as z:
            for f in gallery():
                z.writestr(ZipInfo(f.name,(2026,12,12,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        outputs=inspect_archive(w,archive)
        (OUT/NAME).write_bytes(archive.read_bytes())
    save("archive",dict(toolSha256=tools(),sha256=digest(OUT/NAME),files={f.name:digest(f) for f in gallery()},
                        archive=NAME,outputs=outputs,activeProcessLimit=1,bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(outputs),digest(OUT/NAME),outputs["128"]["preview"])
if __name__=="__main__":bundle()
