"""Rebuild the contracts with only the bundle, then verify real task identities."""
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_logic import *
import subprocess

NAME="OMNIS_조건과작업확인_Windows-x64.zip"
SCRIPT=ROOT/"examples/edit/조건확인.ps1"
BASE=ROOT/"examples/edit/작업선택.ps1"
PACK=OUT/"launches/send3.ons"
WAIT=ROOT/"tests/조건선택.omni"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",SCRIPT,BASE,PACK,PACK.with_suffix('.jsonl'),WAIT,RULE,ROOT/'tests/누적확인.omni']

def demo(stage):
    exe=stage/FILES[0];results={}
    edits=read("launch")["cases"]["3"]["edits"]
    def call(name,*args):
        folders=set(stage.iterdir())
        p=subprocess.run(["pwsh","-NoProfile","-File",stage/SCRIPT.name,*args],
                         cwd=stage.parent,capture_output=True,timeout=90)
        assert p.returncode==0 and not p.stderr,(p.stdout.decode(),p.stderr.decode())
        lines=p.stdout.decode().splitlines()
        folders=set(stage.iterdir())-folders
        files={}
        if name=="조건":
            folder,=folders
            assert len(lines)==4
            for line,(tag,answer) in zip(lines,[("그리고거짓","거짓"),("그리고참","모름"),("또는거짓","모름"),("또는참","참")]):
                b=folder/(tag+".obc")
                flow=json.loads(ok(exe,"check-tasks",b))
                log=parsed(ok(exe,"audit-tasks",b,"--events","--responsibility"),b)
                row,=combine(log,flow)
                want=f'성공("{answer}")'
                assert log.end["value"]==want and want in line and row["readTickets"]==int(answer=="참")
                assert labels(flow)==["wait" if answer=="참" else "drop"]
                files[tag]=digest(b)
        elif name in edits:
            folder,=folders
            info=edits[name]
            assert digest(folder/"send3.ons")==info["candidate"] and digest(folder/"변경후.obc")==info["image"]
            assert info["answer"] in lines[-2]
            lines[-1]=lines[-1].split("새 후보")[0].strip()
            files={f.name:digest(f) for f in folder.iterdir()}
        else:
            assert not folders
            if name.startswith("미리"):
                info=edits[name[2:]]
                assert f"{info['reads']}장 읽음" in lines[0] and f"3-{info['pick']+2}-1/{info['reads']}/2" in lines[1]
            elif name=="질문":assert "몇 장" in lines[0]
            else:assert lines[-1].startswith("보류")
        results[name]=dict(preview=lines,files=files)
    call("조건","-조건");call("미정");call("회차","-범위","특정회차")
    common=["-범위","문장전체"]
    call("질문",*common);call("취소",*common,"-읽음","보류")
    for label,info in edits.items():
        n=str(info["reads"]);value=f"3-{info['pick']+2}-1/{n}/2"
        call("미리"+label,*common,"-읽음",n)
        call(label,*common,"-읽음",n,"-확인",value)
        call("불일치"+label,*common,"-읽음",str((int(n)+1)%3),"-확인",value)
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
    print("PASS",len(outputs),digest(OUT/NAME),outputs["조건"]["preview"])
if __name__=="__main__":bundle()
