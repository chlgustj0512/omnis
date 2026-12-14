"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_routes import ROOT,OUT,STAGE,FILES,DEMO as SOURCE,STOP,SKIP,ok,digest,execute
from test_standalone_build import single_process

NAME="OMNIS_반복작업과수량수정_Windows-x64.zip"
DEMO=ROOT/"examples/edit/포장수량체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,SOURCE,STOP,SKIP,OUT/'launches/send3.ons']
def run_demo(stage,info):
    prior=set(stage.glob("포장체험-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==7 and "후보 0곳" in lines[0] and "위치 0곳" in lines[0],lines
    assert "한 번만" in lines[1] and "지나침" in lines[2] and "모두 기다림" in lines[3],lines
    assert "성공(9) → 성공(10)" in lines[5],lines
    sub,=set(stage.glob("포장체험-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    review=json.loads((OUT/"launch.json").read_bytes())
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
        for name,src in (("접수중단",STOP),("빈반복",SKIP),("변경전",OUT/"launches/send3.ons")):
            dest=work/(name+".obc")
            single_process([exe,"build",stage/src.name,dest,"--review-tasks"],work)
            single_process([exe,"check-tasks",dest],work)
            products[dest.name]=digest(dest)
        info=review["cases"]["3"];edit=info["edits"]["일부"]
        command,revision,*fields=edit["command"]
        original=stage/"send3.ons"
        candidate=work/"수량변경.ons"
        single_process([exe,command,original,revision,candidate,*fields],work)
        assert digest(candidate)==edit["candidate"]
        products[candidate.name]=digest(candidate)
        result=work/"변경후.obc"
        single_process([exe,"build",candidate,result,"--review-tasks"],work)
        single_process([exe,"run",result],work)
        assert ok(exe,"run",result).decode().strip()==edit["answer"]
        products[result.name]=digest(result)
        # The readable example must reproduce the same behavior.
        demo=work/"plain.obc";single_process([exe,"build",stage/SOURCE.name,demo],work)
        assert ok(exe,"run",demo).decode().strip()==info["before"]
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
