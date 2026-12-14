"""Rebuild the contracts with only the bundle, then verify real task identities."""
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_shifts import *
from test_shift_contract import RULE
import subprocess

NAME="OMNIS_반복계산과작업선택_Windows-x64.zip"
SCRIPT=ROOT/"examples/edit/작업선택.ps1"
PACK=OUT/"launches/send3.ons"
WAIT=ROOT/"tests/누적확인.omni"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",SCRIPT,PACK,WAIT,RULE]

def demo(stage):
    exe=stage/FILES[0];results={}
    edits=read("launch")["cases"]["3"]["edits"]
    def call(name,*args):
        folders=set(stage.glob("작업선택-*"))
        p=subprocess.run(["pwsh","-NoProfile","-File",stage/SCRIPT.name,*args],
                         cwd=stage.parent,capture_output=True,timeout=90)
        assert p.returncode==0 and not p.stderr,(p.stdout.decode(),p.stderr.decode())
        lines=p.stdout.decode().splitlines()
        folders=set(stage.glob("작업선택-*"))-folders
        if name in ("미정","회차"):
            assert not folders and lines[0].startswith("보류")
            results[name]=dict(preview=lines);return
        folder,=folders
        if name=="계산":
            for tag,label,seen,answer in (("같을때","wait",1,16387),("작을때","drop",0,16384)):
                b=folder/(tag+".obc")
                flow=json.loads(ok(exe,"check-tasks",b))
                log=parsed(ok(exe,"audit-tasks",b,"--events","--responsibility"),b)
                row,=combine(log,flow)
                assert row["readTickets"]==seen and labels(flow)==[label] and flow["integerRounds"]==16384
                assert f"성공({answer})" in lines[1-seen]
        else:
            for i,r in enumerate((1,0,2),1):assert f"3-{i+2}-1/{r}/2" in lines[i+1]
            if name in edits:
                info=edits[name]
                assert digest(folder/"send3.ons")==info["candidate"] and digest(folder/"변경후.obc")==info["image"]
                assert info["answer"] in lines[-2]
                lines[-1]=lines[-1].split("새 후보")[0].strip()
            else:
                assert not (folder/"send3.ons").exists()
                assert lines[-1].startswith("미리 보기" if name=="보기" else "보류")
        results[name]=dict(preview=lines,files={f.name:digest(f) for f in folder.iterdir()})
    call("계산","-계산");call("미정");call("회차","-범위","특정회차")
    common=["-범위","문장전체"]
    call("보기",*common)
    for label,info in edits.items():
        i=info["pick"];value=f"3-{i+2}-1/{info['reads']}/2"
        call(label,*common,"-선택",str(i),"-확인",value)
        call("불일치"+label,*common,"-선택",str(i%3+1),"-확인",value)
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
    for src in (WAIT,PACK):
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
    print("PASS",len(outputs),digest(OUT/NAME),outputs["계산"]["preview"])
if __name__=="__main__":bundle()
