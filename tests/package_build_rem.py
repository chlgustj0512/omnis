"""Standalone ZIP. Verify each command against the extracted bytes."""
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_rem import ROOT,OUT,STAGE,tools,save,read,ok,packed,digest,tempfile,Path,DEMO,ZERO,json
from test_task_pc_edit import two_calls
from test_build_routes import FILES
import subprocess

NAME="OMNIS_정수나머지와기계어검증_Windows-x64.zip"
RV=DEMO.with_name("나머지확인.ps1")
SLOT=ROOT/"examples/edit/호출확인.ps1"
PACK=OUT/"두호출.ons"

def gallery():
    return [*(STAGE/f for f in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,RV,SLOT,PACK]

def inspect_archive(w,archive):
    dest=w/"압축 해제";dest.mkdir()
    with ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))==len(gallery())
        for f in gallery():
            raw=z.read(f.name);assert raw==f.read_bytes()
            (dest/f.name).write_bytes(raw)
    exe=dest/FILES[0]
    for name in ("generator","contracts"):
        b=w/(name+".obc")
        single_process([exe,"build",dest/(name+".omni"),b],w)
        assert digest(b)==digest(dest/b.name)
    src=dest/DEMO.name;elf=w/"기계어.elf"
    for args in (["build",src,elf,"--rv64","주함수"],["map-rv64",src,"주함수"],["verify-rv64",elf,src,"주함수"]):
        single_process([exe,*args],w)
    assert ok(exe,"verify-rv64",elf,src,"주함수").strip()==b"21"
    result={}
    def run(name,script,*args):
        existing=set(dest.iterdir())
        r=subprocess.run(["pwsh","-NoProfile","-File",dest/script.name,*args],cwd=w,capture_output=True,timeout=60)
        assert not r.returncode and not r.stderr,(r.stdout.decode(),r.stderr.decode())
        lines=r.stdout.decode().splitlines()
        folders=list(set(dest.iterdir())-existing)
        assert len(folders)<=1
        result[name]=dict(preview=[s.split("새 후보 ")[0].strip() if "새 후보 " in s else
                                s[s.index(" [5-2]"):] if ZERO in s else s for s in lines],
                         files={f.name:digest(f) for d in folders for f in d.iterdir()})
        return lines,folders
    for entry,want in (("주함수","21"),("음수","-2"),("최솟값","0"),("잘못된계산",ZERO)):
        lines,dirs=run(entry,RV,"-시작",entry)
        folder,=dirs
        assert {x.name for x in folder.iterdir()}=={"계산.elf","계산.obc"}
        if want==ZERO:assert "[5-2] "+ZERO in lines[-1]
        else:
            assert lines[0].endswith("기계어 "+want)
            assert ok(exe,"run",folder/"계산.obc",entry).strip().decode()==want
            assert ok(exe,"verify-rv64",folder/"계산.elf",src,entry).strip().decode()==want
    data=read("positions")
    assert data["package"]==digest(PACK)
    for name,args in [("문장",[]),("확인만",["-확인","2/a/3/7"]),("서로다름",["-호출","1","-확인","2/a/3/7"])]:
        lines,dirs=run(name,SLOT,*args)
        assert not dirs and lines[-1].startswith("보류")
    for k,case in enumerate(data["cases"],1):
        args=("-호출",str(k))
        lines,dirs=run(f"보기{k}",SLOT,*args)
        assert not dirs and f'명령 {case["position"]} ' in lines[1]
        lines,dirs=run(f"변경{k}",SLOT,*args,"-확인",f"{k}/a/3/7")
        folder,=dirs
        assert digest(folder/PACK.name)==case["sha256"] and "검사 통과" in lines[-1]
    assert all(digest(dest/f.name)==digest(f) for f in gallery())
    return result

def bundle():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);archive=w/NAME
        p=packed(w,"double",two_calls())
        assert digest(p)==read("positions")["package"]
        PACK.write_bytes(p.read_bytes())
        with ZipFile(archive,"w") as z:
            for f in gallery():
                z.writestr(ZipInfo(f.name,(2026,12,12,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        outputs=inspect_archive(w,archive)
        (OUT/NAME).write_bytes(archive.read_bytes())
    save("archive",dict(toolSha256=tools(),sha256=digest(OUT/NAME),files={f.name:digest(f) for f in gallery()},
                        archive=NAME,outputs=outputs,activeProcessLimit=1,bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(outputs),digest(OUT/NAME),outputs["주함수"]["preview"])
if __name__=="__main__":bundle()
