"""Rebuild the contracts with only the bundle, then verify real task identities."""
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_demand import *
from test_build_reread import parsed,combine
import subprocess

NAME="OMNIS_입력검사와바로선택_Windows-x64.zip"
SCRIPT=ROOT/"examples/edit/문장확인.ps1"
PACK=OUT/"siblings/two.ons"
WAIT=ROOT/"tests/같은입력.omni"
NINE=ROOT/"tests/아홉입력.omni"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",SCRIPT,PACK,PACK.with_suffix('.jsonl'),WAIT,NINE,RULE]

def demo(stage):
    exe=stage/FILES[0];results={}
    edits=read("locations")["cases"]["3"]["edits"]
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
            for i,line in enumerate(lines):
                op="그리고" if i<2 else "또는"
                val=("거짓","참")[i%2]
                b=folder/(op+".obc")
                flow=json.loads(ok(exe,"check-tasks",b))
                log=parsed(ok(exe,"audit-tasks",b,"--events","--responsibility","주함수","--arg",val),b)
                row,=combine(log,flow)
                want='성공(3)' if i>=2 else '성공(0)'
                assert log.end["value"]==want and want in line and row["readTickets"]==int(i>=2)
                assert labels(flow)==["wait" if i>=2 else "drop"]
                files[op]=digest(b)
        elif name.startswith("아홉"):
            folder,=folders
            b=folder/"아홉입력.obc"
            bits=args[-1]
            flags=[x for digit in bits for x in ("--arg","참" if digit=="1" else "거짓")]
            flow=json.loads(ok(exe,"check-tasks",b))
            log=parsed(ok(exe,"audit-tasks",b,"--events","--responsibility","주함수",*flags),b)
            row,=combine(log,flow)
            assert log.end["value"] in lines[0] and bits in lines[0] and labels(flow)==["mixed"]
            assert row["readTickets"]==int(bits[0]==bits[-1]) and not flow.get("truthSplits")
            files[b.name]=digest(b)
        elif name in edits or name in ("직접1","직접2"):
            folder,=folders
            info=edits[name[-1]]
            assert digest(folder/"two.ons")==info["candidate"] and digest(folder/"변경후.obc")==info["image"]
            assert info["answer"] in lines[-3] and info["path"] in lines[-3] and info["candidate"] in lines[-2].lower()
            lines[-1]=lines[-1].split("새 후보")[0].strip()
            files={f.name:digest(f) for f in folder.iterdir()}
        else:
            if name in ("미정","회차","동시지정"):assert not folders
            else:
                folder,=folders
                assert {p.name for p in folder.iterdir()}=={"변경전.obc"}
            if name=="미리":
                assert all(info["path"]+"/1/2" in "\n".join(lines) for info in edits.values())
            elif name.startswith("보기"):
                label=name[-1]
                text="\n".join(lines)
                assert edits[label]["path"]+"/1/2" in text and edits[str(3-int(label))]["path"]+"/1/2" not in text
                assert edits[label]["traces"]["compact"][3]["preview"]["statement"] in text
                assert lines[-1].startswith("미리 보기")
            else:assert lines[-1].startswith("보류")
        results[name]=dict(preview=lines,files=files)
    call("조건","-조건");call("미정");call("회차","-범위","특정회차")
    common=["-범위","문장전체"]
    call("미리",*common)
    call("번호만",*common,"-선택","1")
    call("위치만",*common,"-확인",edits["2"]["path"]+"/1/2")
    for label,info in edits.items():
        value=info["path"]+"/1/2"
        call(label,*common,"-선택",label,"-확인",value)
        call("불일치"+label,*common,"-선택",str(3-int(label)),"-확인",value)
        call("보기"+label,*common,"-위치",info["path"])
        call("직접"+label,*common,"-위치",info["path"],"-확인",value)
        call("위치불일치"+label,*common,"-위치",edits[str(3-int(label))]["path"],"-확인",value)
        assert results["직접"+label]["files"]==results[label]["files"]
    call("동시지정",*common,"-위치","2-3-1","-선택","1")
    call("다른위치",*common,"-위치","2-5-1","-확인","2-5-1/2/2")
    for bits in ("100000001","100000000","011111110","011111111"):call("아홉"+bits,"-아홉입력",bits)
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
    for src in (WAIT,PACK,NINE):
        b=w/(src.stem+".obc")
        once("build",stage/src.name,b,"--review-tasks")
        args=["주함수","--arg","참"] if src==WAIT else []
        if src==NINE:args=["주함수",*(["--arg","참"]*9)]
        once("check-tasks",b);once("run",b,*args);once("audit-tasks",b,"--events","--responsibility",*args)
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
