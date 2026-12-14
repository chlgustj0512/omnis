"""Portable demo. Verify both the existing editor and selective restore after extraction."""
import undo_release as rel
rel.setup()
import package_build_args as old
from package_build_args import (ROOT,TOOL,OUT,STAGE,FILES,DEMO,SAMPLE,tools,read,save,digest,Path,tempfile,
                                json,single_process,ok,call,ZipFile,ZipInfo,ZIP_DEFLATED,subprocess)
from unittest.mock import patch
SCRIPT=ROOT/"tests/선택복구.ps1"
NAME="OMNIS_선택복구_Windows-x64.zip"
base_gallery=old.gallery
def gallery():
    return [*base_gallery(),OUT/"바꾼주문.ons",SCRIPT,OUT/"OMNIS_선택복구.html"]

def inspect_archive(w,archive):
    with patch.object(old,"gallery",gallery):
        checks=old.inspect_archive(w,archive)
    dest=w/"직접 편집"
    exe=dest/FILES[0]
    pair=read("restore")["cases"]["orders"]
    panel=pair["panel"]
    key=panel["key"]
    before=dest/SAMPLE.name;current=dest/"바꾼주문.ons"
    base=[before,panel["menu"]["before"],current,panel["menu"]["current"]]
    target=w/"copy.ons"
    proposal=pair["sets"]["2"]["plan"]
    args=[*base,key,target,proposal["ticket"],"2"]
    for params in (["diff-args",*base],["plan-undo",*base,key,"2"],["undo-args",*args],["verify-undo",*args]):
        single_process([exe,*params],w)
    assert digest(target)==pair["sets"]["2"]["candidate"]
    def example(key,params,answer,want=None,fails=False):
        initial=set(dest.iterdir())
        r=subprocess.run(["pwsh","-NoProfile","-File",dest/SCRIPT.name,*params],cwd=w,
            input=(answer+"\n").encode(),capture_output=True,timeout=60)
        text=r.stdout.decode()
        assert all(x in text for x in ("포장함 → 포장 안 함","수량   3 → 2","상품   차 → 우유")),text
        if fails:assert r.returncode and "목록에 있는 번호" in r.stderr.decode(),r.stderr
        else:assert not r.returncode and not r.stderr,(text,r.stderr.decode())
        if not want:
            assert initial==set(dest.iterdir())
            checks[key]=dict(saved=False,rejected=fails)
            return
        folder,=set(dest.iterdir())-initial
        assert {f.name for f in folder.iterdir()}=={"복구주문.ons","복구주문.obc"}
        file=folder/"복구주문.ons";b=folder/"복구주문.obc"
        assert digest(file)==pair["sets"][want]["candidate"]
        output=ok(exe,"run",b).decode().strip()
        assert output in text
        count=2 if "2" in want else 3
        wrapped="1" not in want
        amount=2000*count+500*wrapped
        label="우유" if "3" in want else "차"
        assert output.endswith(f'주문표(상품: "{label}", 수량: {count}, 포장: {"참" if wrapped else "거짓"}, 금액: {amount})]')
        assert text.count("[복구]")==len(want.split(".")) and text.count("[유지]")+text.count("[복구]")==3
        checks[key]=dict(saved=True,result=output,files={f.name:digest(f) for f in folder.iterdir()})
    example("inspect",["-미리보기"],"")
    example("dry",["-항목","2","-미리보기"],"")
    example("cancelSelection",[],"")
    example("cancelUndo",["-항목","2"],"0")
    example("repeated",["-항목","1 1"],"1",fails=True)
    example("digits",["-항목","12"],"1",fails=True)
    for subset in pair["sets"]:
        example("restore"+subset,[]," ".join(reversed(subset.split(".")))+"\n1",subset)
    assert all(digest(dest/f.name)==digest(f) for f in gallery())
    return checks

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
    print("PASS",len(outputs),digest(OUT/NAME),outputs["restore2"])
if __name__=="__main__":bundle()
