"""Release the native commands and interactive Korean example with fixed source identities."""
from test_argument_edits import (ROOT,TOOL,OUT,STAGE,FILES,DEMO,SAMPLE,CALL,CHANGES,tools,read,save,digest,
                                 Path,tempfile,json,single_process,ok,call)
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess

NAME="OMNIS_두주문_Windows-x64.zip"
SCRIPT=DEMO.with_name("두주문확인.ps1")
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,SAMPLE,SCRIPT]

def inspect_archive(w,archive):
    dest=w/"직접 편집";dest.mkdir()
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
    p=dest/SAMPLE.name;rev=json.loads(p.read_bytes())["revision"]
    ref=read("arguments")["demo"]
    q=w/"test.ons"
    ticket=ref["plan"]["ticket"]
    for args in (["arg-sites",p,rev,CALL],["plan-args",p,rev,*CHANGES],
                 ["edit-args",p,rev,q,ticket,*CHANGES],["verify-args",p,rev,q,ticket,*CHANGES]):
        single_process([exe,*args],w)
    assert digest(q)==ref["candidate"] and digest(p)==ref["source"]
    results={}
    for k,args,answer in (("preview",["-미리보기"],""),("cancel",[],"0"),("right",[],"1"),
                          ("left",["-방향","왼쪽","-수량","5","-상품","커피"],"1")):
        before=set(dest.iterdir())
        r=subprocess.run(["pwsh","-NoProfile","-File",dest/SCRIPT.name,*args],cwd=w,
                         input=(answer+"\n").encode(),capture_output=True,timeout=60)
        assert not r.returncode and not r.stderr,(r.stdout.decode(),r.stderr.decode())
        lines=r.stdout.decode().splitlines()
        assert any("우유 → " in x for x in lines),lines
        if answer!="1":
            assert before==set(dest.iterdir()) and ("취소" if k=="cancel" else "미리 보기만") in lines[-1],lines
            results[k]=dict(saved=False)
            continue
        folder,=set(dest.iterdir())-before
        assert {f.name for f in folder.iterdir()}=={"바꾼주문.ons","바꾼주문.obc"}
        new=folder/"바꾼주문.ons";b=folder/"바꾼주문.obc"
        text=ok(exe,"run",b).decode().strip()
        assert text in lines and "4000" in text
        if k=="right":
            assert digest(new)==ref["candidate"] and "6500" in text and text.index("우유")<text.index("차")
        else:assert "10500" in text and text.index("우유")>text.index("커피")
        results[k]=dict(saved=True,value=text,files={f.name:digest(f) for f in folder.iterdir()})
    assert all(digest(dest/f.name)==digest(f) for f in gallery())
    return results
def bundle():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);archive=w/NAME
        with ZipFile(archive,"w") as z:
            for f in gallery():
                z.writestr(ZipInfo(f.name,(2026,12,13,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        outputs=inspect_archive(w,archive)
        (OUT/NAME).write_bytes(archive.read_bytes())
    save("archive",dict(toolSha256=tools(),sha256=digest(OUT/NAME),files={f.name:digest(f) for f in gallery()},
                        archive=NAME,outputs=outputs,activeProcessLimit=1,bytes=(OUT/NAME).stat().st_size))
    print("PASS",digest(OUT/NAME),outputs["right"])
if __name__=="__main__":bundle()
