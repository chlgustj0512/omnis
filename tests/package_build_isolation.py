"""Check all menu choices and the independent diagnostic in an isolated release folder."""
import isolation_release as rel
from isolation_release import ROOT,OUT,FILES,Path,digest,tempfile,json
from test_build_routes import STAGE,tools,ok,read,save,DEMO as SOURCE
from test_build_isolation import DEMO as LIMIT
from test_standalone_build import single_process
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess

NAME="OMNIS_범위선택과분리검사_Windows-x64.zip"
DEMO=ROOT/"examples/edit/범위선택.ps1"

def gallery():
    return [*(STAGE/k for k in FILES),STAGE/"contracts.omni",STAGE/"generator.omni",
            ROOT/"src/bootstrap/lex/UNICODE-LICENSE.txt",DEMO,SOURCE,LIMIT,OUT/"launches/send3.ons"]

def run_demo(stage,info):
    results={}
    def play(name,*args):
        before=set(stage.glob("범위체험-*"))
        proc=subprocess.run(["pwsh","-NoProfile","-File",stage/DEMO.name,*args],
                            cwd=stage.parent,capture_output=True,timeout=90)
        assert proc.returncode==0 and not proc.stderr,(name,proc.stdout.decode(),proc.stderr.decode())
        lines=proc.stdout.decode().splitlines()
        folders=set(stage.glob("범위체험-*"))-before
        files={f.name:digest(f) for folder in folders for f in folder.iterdir()}
        results[name]=dict(output=[s.split("새 후보")[0].strip() for s in lines],products=files)
        return lines,files
    for label,args in [("기본",[]),("한 회차",["-범위","특정회차","-열람","일부","-확인","3-3-1"])]:
        lines,files=play(label,*args)
        assert not files and len(lines)==1 and "보류" in lines[0]
    lines,files=play("검사","-분리검사")
    assert "32768" in lines[0] and set(files)=={"분리검사.obc"}
    args=["-범위","문장전체"]
    for name,tail in [("미리 보기",[]),("위치 없음",["-열람","전부"]),("불일치",["-열람","일부","-확인","3-5-1"])]:
        lines,files=play(name,*args,*tail)
        assert files=={"변경전.obc":info["context"]["image"]} and len(lines)==4
        assert ("보류" if name=="불일치" else "미리 보기") in lines[-1]
    for label,edit in info["edits"].items():
        path=f'3-{edit["pick"]+2}-1'
        lines,files=play(label,*args,"-열람",label,"-확인",path)
        assert edit["answer"] in lines[-2] and len(lines)==5
        assert files=={"변경전.obc":info["context"]["image"],"send3.ons":edit["candidate"],"변경후.obc":edit["image"]}
    assert digest(stage/"send3.ons")==info["package"]
    return results

def bundle():
    rel.setup()
    runtime=tools()
    info=read("launch")["cases"]["3"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp);stage=w/"체험판 검수";stage.mkdir()
        archive=w/NAME
        with ZipFile(archive,"w") as z:
            for f in gallery():
                z.writestr(ZipInfo(f.name,(2026,12,12,0,0,0)),f.read_bytes(),compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and len(set(z.namelist()))==len(gallery())
            for f in gallery():(stage/f.name).write_bytes(z.read(f.name))
        exe=stage/FILES[0]
        def once(*args):single_process([exe,*args],w)
        for name in ("generator","contracts"):
            image=w/(name+".obc")
            once("build",stage/(name+".omni"),image)
            assert digest(image)==runtime[image.name]
        for source in (LIMIT,SOURCE,OUT/"launches/send3.ons"):
            image=w/(source.stem+".obc")
            once("build",stage/source.name,image,"--review-tasks")
            once("check-tasks",image)
            if source!=LIMIT:assert ok(exe,"run",image).decode().strip()==info["before"]
        for label,item in info["edits"].items():
            cmd,base,*rest=item["command"]
            (w/label).mkdir()
            candidate=w/label/"send3.ons";image=w/(label+".obc")
            once(cmd,stage/"send3.ons",base,candidate,*rest)
            assert digest(candidate)==item["candidate"]
            once("build",candidate,image,"--review-tasks")
            once("run",image)
            assert digest(image)==item["image"]
        previews=run_demo(stage,info)
        assert all(digest(stage/f.name)==digest(f) for f in gallery())
        (OUT/NAME).write_bytes(archive.read_bytes())
    save("archive",dict(toolSha256=runtime,sha256=digest(OUT/NAME),files={f.name:digest(f) for f in gallery()},
                        archive=NAME,preview=previews,activeProcessLimit=1,bytes=(OUT/NAME).stat().st_size))
    print("PASS",len(previews),digest(OUT/NAME))

if __name__=="__main__":bundle()
