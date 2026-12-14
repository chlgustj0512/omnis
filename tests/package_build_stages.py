"""Package verified native queries and run the examples in an isolated directory."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,subprocess,tempfile
from test_build_stages import ROOT,OUT,STAGE,FILES,EARLY,EXAMPLE,LOSS,uid,ok,digest,revision
from test_standalone_build import single_process

NAME="OMNIS_배송비와입력검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/배송체험.ps1"
def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,LOSS,EARLY,EXAMPLE,OUT/"배송비사본.ons"]
def run_demo(stage,info):
    prior=set(stage.glob("배송결과-*"))
    process=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name],cwd=stage.parent,capture_output=True,timeout=90)
    assert process.returncode==0 and not process.stderr,(process.stdout.decode(),process.stderr.decode())
    lines=process.stdout.decode().splitlines()
    assert len(lines)==7 and "[3, 3000, 6000]" in lines[1] and "특급배송" in lines[2]
    assert "[3, 3500, 6000]" in lines[3] and "E_UNHANDLED" in lines[4] and "주소 없음" in lines[5],lines
    sub,=set(stage.glob("배송결과-*"))-prior
    assert {p.name:digest(p) for p in sub.iterdir()}==info
    return lines[:-1]
def bundle():
    filelist=gallery()
    runtime={k:digest(STAGE/k) for k in FILES}
    copied=json.loads((OUT/"field.json").read_bytes())
    review=json.loads((OUT/"stages.json").read_bytes())
    assert copied["toolSha256"]==review["toolSha256"]==runtime
    sample=copied["demo"]["graphs"][0]
    products={"배송비사본.obc":copied["demo"]["before"]["image"],"일반요금변경.obc":copied["demo"]["after"]["image"],
              "일반요금변경.ons":digest(OUT/"일반요금변경.ons"),"주소먼저.obc":json.loads((OUT/"cost.json").read_bytes())["builds"][EARLY.name]["obcSha256"]}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d);stage=work/"배송 확인";stage.mkdir()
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
        p=stage/"배송비사본.ons"
        cmd=[exe,"uses-of",p,revision(p),"--field",uid("2-2","parcel"),uid("1-3","parcel")]
        single_process(cmd,work);assert json.loads(ok(*cmd))==sample
        single_process(cmd[:-1],work,success=False)
        for name in ("generator","contracts"):
            dst=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),dst],work)
            assert digest(dst)==runtime[dst.name]
        for src in (p,stage/EARLY.name):
            dst=work/src.with_suffix(".obc").name
            single_process([exe,"build",src,dst],work);single_process([exe,"check",dst],work)
            single_process([exe,"run",dst],work)
            assert digest(dst)==products[dst.name],(dst.name,digest(dst),products[dst.name])
        single_process([exe,"build",stage/LOSS.name,work/"never.obc","--explain-results"],work,success=False)
        assert not (work/"never.obc").exists()
        preview=run_demo(stage,products)
        assert all(digest(stage/f.name)==digest(f) for f in filelist)
        (OUT/NAME).write_bytes(archive.read_bytes())
    data={"toolSha256":runtime,"archive":NAME,"sha256":digest(OUT/NAME),"files":{f.name:digest(f) for f in filelist},
          "products":products,"preview":preview,"path":"","activeProcessLimit":1,"bytes":(OUT/NAME).stat().st_size}
    (OUT/"archive.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["sha256"],preview)
if __name__=="__main__":bundle()
