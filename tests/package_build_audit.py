"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_audit import ROOT,OUT,STAGE,FILES,MISS,FOUND,MAIN,LIB,ok,digest,revision
from test_standalone_build import single_process

NAME="OMNIS_작업결과와모듈검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/작업체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,MISS,FOUND,MAIN,LIB,OUT/"작업분기.ons",OUT/"작업.lock"]
def run_demo(stage,info):
    prior=set(stage.glob("작업결과-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==5 and "성공(7)  읽지 않은 실패 1건" in lines[0] and "저장 공간 부족" in lines[1]
    assert "읽지 않은 실패 0건" in lines[1] and "1-4-1-1, 1-4-2-1" in lines[2] and "1-4-1-1  성공(성공(7))" in lines[3],lines
    sub,=set(stage.glob("작업결과-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    review=json.loads((OUT/"sites.json").read_bytes())
    cost=json.loads((OUT/"cost.json").read_bytes())
    assert review["toolSha256"]==cost["toolSha256"]==runtime
    sample=review["linked"]["참"]
    products={p.with_suffix(".obc").name:cost["builds"][p.name]["obcSha256"] for p in (MISS,FOUND)}
    products["작업연결.obc"]=digest(OUT/"작업연결.obc")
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
        lock,lib,main=stage/"작업.lock",stage/"작업분기.ons",stage/MAIN.name
        cmd=[exe,"effects-linked","2",lock,main,lib,"--sites","task.wait","current"]
        single_process(cmd,work);assert json.loads(ok(*cmd))==sample["static"]
        single_process(cmd[:-1],work,success=False)
        for name in ("generator","contracts"):
            dst=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),dst],work)
            assert digest(dst)==runtime[dst.name]
        for src in (stage/MISS.name,stage/FOUND.name,main):
            dst=work/src.with_suffix(".obc").name
            flags=["--lock",lock,"--library",lib] if src==main else []
            single_process([exe,"build",src,dst,*flags],work);single_process([exe,"check",dst],work)
            single_process([exe,"audit-tasks",dst],work)
            assert digest(dst)==products[dst.name],(dst.name,digest(dst),products[dst.name])
        cmd=[exe,"audit-tasks",dst,"--events"]
        single_process(cmd,work)
        assert ok(*cmd)==(OUT/"captures/linked-참.jsonl").read_bytes()
        single_process([exe,"audit-tasks",main],work,success=False)
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
