"""Standalone ZIP. Verify each command against the extracted bytes."""
import small_release as rel
rel.setup()
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from test_standalone_build import single_process
from test_build_exact import ROOT,OUT,STAGE,tools,save,read,ok,digest,tempfile,Path,DEMO,ZERO,json,EXAMPLES,FILES
import subprocess

NAME="OMNIS_작은기계어_Windows-x64.zip"
SCRIPT=DEMO.with_name("작은기계어확인.ps1")

def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,SCRIPT]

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
    for args in (["build",src,elf,"--rv64","주함수","--exact-small"],["map-rv64",src,"주함수","--exact-small"],
                 ["verify-rv64",elf,src,"주함수","--exact-small"]):
        single_process([exe,*args],w)
    assert ok(exe,"verify-rv64",elf,src,"주함수","--exact-small").strip()==b"1/2"
    result={}
    for k,(entry,want) in enumerate(EXAMPLES.items()):
        before=set(dest.iterdir())
        r=subprocess.run(["pwsh","-NoProfile","-File",dest/SCRIPT.name,"-시작",entry],cwd=w,capture_output=True,timeout=60)
        assert not r.returncode and not r.stderr,(r.stdout.decode(),r.stderr.decode())
        folder,=set(dest.iterdir())-before
        lines=r.stdout.decode().splitlines()
        assert len(lines)==3 and {x.name for x in folder.iterdir()}=={"일반.obc","정확.elf"}
        size=read("small")["cases"][f"text{k}"]
        assert lines[0]==f"기계어 크기  |  전체 {size['full']}바이트  |  필요한 부분 {size['small']}바이트  |  줄어든 크기 {size['omitted']}바이트"
        if want==ZERO:assert "문장 1-4" in lines[1] and ZERO in lines[1] and "0x" in lines[2]
        else:
            assert lines[1].endswith("기계어 "+want)
            assert ok(exe,"run",folder/"일반.obc",entry).strip().decode()==want
            assert ok(exe,"verify-rv64",folder/"정확.elf",src,entry,"--exact-small").strip().decode()==want
        item=read("exact")["cases"]["text"+str(k)]
        assert digest(folder/"일반.obc")==item["image"]
        assert json.loads(ok(exe,"map-rv64",src,entry,"--exact-small"))["sha256"]==size["sha256"]
        result[entry]=dict(preview=lines,files={f.name:digest(f) for f in folder.iterdir()})
    assert all(digest(dest/f.name)==digest(f) for f in gallery())
    return result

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
    print("PASS",len(outputs),digest(OUT/NAME),outputs["주함수"]["preview"])
if __name__=="__main__":bundle()
