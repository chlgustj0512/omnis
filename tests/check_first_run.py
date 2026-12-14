"""Run the checkout launcher with missing, current and legacy build locations."""
from pathlib import Path
import os,shutil,subprocess,sys
from tempfile import TemporaryDirectory
ROOT=Path(__file__).resolve().parents[1]
EXPECTED=["5","참","10","1267650600228229401496703205376","등록된 연락처 없음","60","[30, 35]"]

def launch(home,missing):
    p=subprocess.run([os.environ["ComSpec"],"/d","/c",r".\첫걸음.cmd --no-pause"],
                        cwd=home,capture_output=True,timeout=45)
    output=p.stdout.decode("utf8").splitlines()
    assert not p.stderr,(p.returncode,p.stderr[:150])
    if missing:
        assert p.returncode==2 and "BUILD.md" in p.stdout.decode("utf8")
    else:
        assert p.returncode==0 and [s for s in output if s in EXPECTED]==EXPECTED,output

def check(exe):
    with TemporaryDirectory(prefix="옴니스 첫 실행 ") as name:
        home=Path(name)
        shutil.copyfile(ROOT/"첫걸음.cmd",home/"첫걸음.cmd")
        shutil.copytree(ROOT/"examples",home/"examples")
        launch(home,True)
        (home/"build").mkdir()
        legacy=home/"build/omnis.exe"
        shutil.copyfile(exe,legacy)
        launch(home,False)
        (home/"build/first").mkdir()
        shutil.copyfile(exe,home/"build/first/omnis.exe")
        # Distinguish the two paths without invoking any earlier program.
        legacy.write_bytes(b"invalid runner")
        launch(home,False)
    return dict(locations=2,missing=1,examples=7)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(check(Path(sys.argv[1]).resolve(strict=True)))
