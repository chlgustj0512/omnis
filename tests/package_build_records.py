"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_record_results import ROOT,OUT,STAGE,FILES,SAFE,LOSS,uid,ok,digest,revision
from test_standalone_build import single_process
from test_result_review import DIRECT,MATCHED

NAME="OMNIS_예약확인과실패검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/예약체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,LOSS,SAFE,DIRECT,MATCHED,
            *(OUT/f.with_suffix(".ons").name for f in (SAFE,DIRECT,MATCHED))]
def run_demo(stage,info):
    prior=set(stage.glob("예약결과-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==7 and "보관 → 최종" in lines[0] and "잔액 부족" in lines[1] and "E_UNHANDLED" in lines[2]
    assert "3곳" in lines[3] and "[거짓, 거짓, 참]" in lines[4] and "금액 다름" in lines[5],lines
    sub,=set(stage.glob("예약결과-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    copied=json.loads((OUT/"copies.json").read_bytes())
    review=json.loads((OUT/"comparison-review.json").read_bytes())
    assert copied["toolSha256"]==review["toolSha256"]==runtime
    sample=copied["paths"]["booking"]["report"]
    products={"예약확인.obc":copied["booking"]["image"],
              **{f.stem+".obc":review["programs"][key]["compiled"]["image"] for key,f in (("direct",DIRECT),("matched",MATCHED))}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);stage=work/"예약 확인";stage.mkdir()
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
        p=stage/"예약확인.ons"
        cmd=[exe,"uses-of",p,revision(p),"--copies",uid("1-2","booking")]
        single_process(cmd,work);assert json.loads(ok(*cmd))==sample
        single_process(cmd[:-1],work,success=False)
        for name in ("generator","contracts"):
            dst=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),dst],work)
            assert digest(dst)==runtime[dst.name]
        for f in (SAFE,DIRECT,MATCHED):
            pkg=stage/f.with_suffix(".ons").name
            dst=work/f.with_suffix(".obc").name
            single_process([exe,"review-results",pkg,revision(pkg)],work)
            single_process([exe,"review-results",pkg,"0"*64],work,success=False)
            single_process([exe,"build",pkg,dst],work);single_process([exe,"check",dst],work)
            single_process([exe,"run",dst],work)
            assert digest(dst)==products[dst.name]
        single_process([exe,"build",stage/LOSS.name,work/"never.obc"],work,success=False)
        assert not (work/"never.obc").exists()
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
