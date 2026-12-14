"""Release the exact standalone files, plus runnable, reviewed Korean examples."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_collections import EXAMPLE,SAFE,LOSS,ROOT,STAGE,FILES,OUT,digest,ok
from test_write_uses import LABELS,QUERY,FILTER

NAME="OMNIS_주문시간과목록검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/주문체험.ps1"

def run_demo(stage,info):
    runs={}
    for key in (*LABELS,"미정"):
        command=["pwsh","-NoProfile","-File",stage/DEMO.name,"-Order",key]
        before=set(stage.glob("주문결과-*"))
        done=subprocess.run(command,cwd=stage.parent,capture_output=True,timeout=90)
        if key=="미정":
            assert done.returncode and before==set(stage.glob("주문결과-*"))
            break
        assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
        text=done.stdout.decode().splitlines()
        assert len(text)==6 and "E_UNHANDLED" in text[3] and key in text[2] and "재료 부족" in text[4],text
        dest,=set(stage.glob("주문결과-*"))-before
        assert digest(dest/(key+".ons"))==info["changes"][key]["sha256"]
        images={p.name:digest(p) for p in sorted(dest.glob("*.obc"))}
        assert len(images)==3 and images[key+".obc"]==info["changes"][key]["image"]
        runs[key]={"output":text[:-1],"images":images}
    return runs

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"uses.json").read_bytes())
    assert runtime==data["toolSha256"]
    info=data["orders"]["0"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"주문시간.ons",DEMO,SAFE,LOSS]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"주문 예제와 독립 도구";stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"주문시간.ons";base=info["revision"]
        query=[exe,"find-reads",pkg,base,*QUERY,*FILTER,"--uses"]
        single_process(query,work)
        single_process([*query,"--and"],work,success=False)
        assert json.loads(ok(*query))==info["query"]
        temp=work/"changes.ons"
        edit=info["changes"]["배달"]["request"]
        request=[pkg,base,temp,*edit]
        denied=work/"denied.ons"
        for args in (edit[:9]+edit[11:],[*edit,"--uses"],[*edit[:10],"1-6",*edit[11:]]):
            single_process([exe,"edit-members",pkg,base,denied,*args],work,success=False)
            assert not denied.exists()
        single_process([exe,"uses-of",pkg,base,edit[10]],work)
        single_process([exe,"edit-members",*request],work)
        single_process([exe,"verify-members",*request],work)
        single_process([exe,"verify-members",pkg,base,temp,*info["changes"]["포장"]["request"]],work,success=False)
        assert digest(temp)==info["changes"]["배달"]["sha256"]
        img=work/"order.obc"
        single_process([exe,"build",temp,img],work)
        single_process([exe,"check",img],work)
        single_process([exe,"run",img],work)
        assert json.loads(ok(exe,"run",img))==info["changes"]["배달"]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_demo(stage,info)
        assert len(preview)==3 and digest(pkg)==info["original"]["sha256"]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,"rejected":3,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":"","unknownOrderRejected":True}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["배달"]["output"])
if __name__=="__main__":bundle()
