"""Test the archived Windows tool and its reviewed-only client from an empty folder."""
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from test_standalone_build import single_process
from test_build_results import NAMES,examples,EXAMPLE,ROOT,STAGE,FILES,OUT,QUERY,DEST,digest,ok

NAME="OMNIS_공연조명과결과검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/공연체험.ps1"

def run_demo(stage,info):
    runs={}
    for scene in NAMES:
        command=["pwsh","-NoProfile","-File",stage/DEMO.name]
        if scene!="독주": command+=["-Scene",scene]
        before=set(stage.glob("공연결과-*"))
        done=subprocess.run(command,cwd=stage.parent,capture_output=True,timeout=90)
        assert not done.returncode and not done.stderr,(done.stdout.decode(),done.stderr.decode())
        text=done.stdout.decode().splitlines()
        assert len(text)==5 and "E_UNHANDLED" in text[3] and scene+"뒤" in text[2],text
        dest,=set(stage.glob("공연결과-*"))-before
        assert digest(dest/(scene+"뒤.ons"))==info["changes"][scene]["sha256"]
        images={p.name:digest(p) for p in sorted(dest.glob("*.obc"))}
        assert len(images)==2
        runs[scene]={"output":text[:-1],"images":images}
    return runs

def bundle():
    runtime={n:digest(STAGE/n) for n in FILES}
    data=json.loads((OUT/"history.json").read_bytes())
    assert runtime==data["toolSha256"]
    info=data["shows"]["0"]
    invalid=OUT/"중단오류.omni"
    invalid.write_bytes(examples()["break-taken"][0].encode())
    assert digest(invalid)==json.loads((OUT/"results.json").read_bytes())["programs"]["break-taken"]["sha256"]
    files=[*(STAGE/n for n in FILES),STAGE/"generator.omni",STAGE/"contracts.omni",
           ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",EXAMPLE,OUT/"공연조명.ons",DEMO,invalid]
    dest=OUT/NAME
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        target=work/NAME
        with ZipFile(target,"w") as z:
            for src in files:
                z.writestr(ZipInfo(src.name,(2026,12,12,0,0,0)),src.read_bytes(),compress_type=ZIP_DEFLATED)
        stage=work/"공연 예제와 독립 도구"; stage.mkdir()
        with ZipFile(target) as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for f in files:
                assert z.read(f.name)==f.read_bytes()
                (stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        pkg=stage/"공연조명.ons"
        base=info["revision"]
        query=[exe,"find-reads",pkg,base,*QUERY,*DEST,"--history"]
        single_process(query,work)
        single_process([*query,"--and"],work,success=False)
        q=json.loads(ok(*query))
        assert q==info["query"]
        temp=work/"changes.ons"
        edit=info["changes"]["독주"]["request"]
        request=[pkg,base,temp,*edit]
        denied=work/"denied.ons"
        for args in (edit[:9]+edit[11:],[*edit,"--history"],[*edit[:10],"2-3-2-12",*edit[11:]]):
            single_process([exe,"edit-members",pkg,base,denied,*args],work,success=False)
            assert not denied.exists()
        single_process([exe,"edit-members",*request],work)
        single_process([exe,"verify-members",*request],work)
        single_process([exe,"verify-members",pkg,base,temp,*info["changes"]["오프닝"]["request"]],work,success=False)
        assert digest(temp)==info["changes"]["독주"]["sha256"]
        img=work/"show.obc"
        single_process([exe,"build",temp,img],work)
        single_process([exe,"check",img],work)
        single_process([exe,"run",img],work)
        assert json.loads(ok(exe,"run",img))==info["changes"]["독주"]["value"]
        for name in ("generator","contracts"):
            image=work/(name+".obc")
            single_process([exe,"build",stage/(name+".omni"),image],work)
            assert digest(image)==runtime[image.name]
        preview=run_demo(stage,info)
        assert len(preview)==3 and digest(pkg)==info["original"]["sha256"]
        dest.write_bytes(target.read_bytes())
    receipt={"archive":dest.name,"sha256":digest(dest),"bytes":dest.stat().st_size,"rejected":3,
             "files":{p.name:digest(p) for p in files},"toolSha256":runtime,"preview":preview,
             "recompiled":["generator.obc","contracts.obc"],"activeProcessLimit":1,"path":""}
    (OUT/"archive.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",dest.name,receipt["sha256"],preview["독주"]["output"])

if __name__=="__main__": bundle()
