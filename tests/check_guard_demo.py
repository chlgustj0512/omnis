"""Check a real command-line preview, opt-in save, and compiled copy."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/"src/tools/guard_demo.py"
SOURCE = ROOT/"examples/review/자리요금.omni"


def check(exe):
    source = SOURCE.read_bytes()
    with TemporaryDirectory(prefix="자리 요금 ") as tmp:
        folder = Path(tmp)
        copy = folder/"reviewed.ons"
        def session(text,code=0):
            result = subprocess.run([sys.executable,"-B","-X","utf8",DEMO,"--exe",exe,"--folder",folder],
                                    input=text.encode(),capture_output=True,timeout=120)
            assert result.returncode==code,(result.stdout,result.stderr)
            return (result.stdout+result.stderr).decode()
        def invoke(*args):
            res = subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
            assert not res.returncode and not res.stderr,res.stderr
            return res.stdout.decode().strip()
        assert "양의 정수" in session("-3\n저장\n",2)
        assert "이미 무료" in session("0\n저장\n")
        assert "입력이 중단" in session("",1)
        assert not copy.exists()
        cancelled = session("\n\n")
        assert "500원" in cancelled and "저장하지 않았습니다" in cancelled and not copy.exists()
        saved = session("750\n저장\n")
        assert "테라스::일행요금" in saved and saved.count("0원 → 750원")==2
        data = copy.read_bytes()
        assert json.loads(data)["revision"] in saved
        assert "기존 사본" in session("300\nsave\n",2) and copy.read_bytes()==data
        image = folder/"result.obc"
        invoke("build",copy,image)
        assert invoke("run",SOURCE)=="[0, 0]" and invoke("run",copy)==invoke("run",image)=="[0, 750]"
        for seat in ("실내요금","테라스요금"):
            for people in (-2,0,1,3,8,100):
                expected = "750" if seat=="테라스요금" and people>0 else "0"
                for file in (copy,image):
                    assert invoke("run",file,seat,"--arg",people)==expected
        assert copy.read_bytes()==data and SOURCE.read_bytes()==source
        return dict(demoSessions=6,observations=24,compiled=True,originalPreserved=True)


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    print(check(Path(sys.argv[1]).resolve(strict=True)))
