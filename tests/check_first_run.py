"""Run the checkout launcher with missing, current and legacy build locations."""
from pathlib import Path
import os,shutil,subprocess,sys
from tempfile import TemporaryDirectory
from check_aggregate import PREVIEW
from check_pagination import PREVIEW as PAGES
ROOT=Path(__file__).resolve().parents[1]
EXPECTED=["5","참","10","1267650600228229401496703205376","등록된 연락처 없음","60","[30, 35]"]

ORDERS="성공([있음(0), 없음, 있음(3500), 있음(1200)])"

def launch(home,missing,linked=False):
    p=subprocess.run([os.environ["ComSpec"],"/d","/c",r".\첫걸음.cmd --no-pause"],
                        cwd=home,capture_output=True,timeout=45)
    output=p.stdout.decode("utf8").splitlines()
    assert not p.stderr,(p.returncode,p.stderr[:150])
    if missing:
        assert p.returncode==2 and "BUILD.md" in p.stdout.decode("utf8")
    else:
        expected=EXPECTED+([ORDERS,PREVIEW,PAGES] if linked else [])
        assert p.returncode==0 and [s for s in output if s in EXPECTED+[ORDERS,PREVIEW,PAGES]]==expected,output
        for number in (8,9,10):
            assert any(s.startswith(f'[{number}]') for s in output)==linked

def prepare(home):
    home.mkdir()
    shutil.copyfile(ROOT/"첫걸음.cmd",home/"첫걸음.cmd")
    shutil.copytree(ROOT/"examples",home/"examples")
    for lib in (Path("src/stdlib/relations/관계.ons"),Path("src/stdlib/aggregate/집계.ons"),
                Path("src/stdlib/relations/관계-쪽조회.ons")):
        (home/lib.parent).mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/lib,home/lib)

def check(exe):
    with TemporaryDirectory(prefix="옴니스 첫 실행 ") as name:
        legacy=Path(name)/"기존 위치"
        prepare(legacy)
        launch(legacy,True)
        (legacy/"build").mkdir()
        shutil.copyfile(exe,legacy/"build/omnis.exe")
        launch(legacy,False)

        # Test precedence in a fresh directory. Never truncate a runner that
        # just exited and may still have a Windows file handle outstanding.
        current=Path(name)/"두 위치"
        prepare(current)
        (current/"build/first").mkdir(parents=True)
        shutil.copyfile(exe,current/"build/first/omnis.exe")
        (current/"build/omnis.exe").write_bytes(b"invalid runner")
        launch(current,False,linked=True)
    return dict(locations=2,missing=1,examples=10,legacyExamples=7)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(check(Path(sys.argv[1]).resolve(strict=True)))
