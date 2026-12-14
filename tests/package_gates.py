"""Make and execute the offline kit without the source tree, installed tools or a network."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZIP_DEFLATED,ZipFile,ZipInfo

from check_gates import ROOT,OUT,EXE,driver,cli,read,digest,copy_same
from explain_gates import DEMO,SOURCE,CLOCK,WAVE
from page_gates import PAGE

GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_같은계산_Windows-x64.zip"
TEXT=r"""옴니스 15-1-6 · 같은 계산을 두 번 하면?

1. OMNIS_같은계산.html을 여세요. 외부 연결 없이 실습할 수 있습니다.
   ‘둘 다 켜기’를 누르면 두 결과가 모두 0입니다.
   ‘미확정과 1’을 누르면 네 가지 신호를 다루는 쪽은 X입니다.
   ‘Z와 0’을 눌러 보세요. 하나가 0이라서 논리곱이 0으로 정해집니다.
   화면 아래에서 원문 1-4와 1-5가 같은 선을 쓰는 이유를 확인할 수 있습니다.
   이 화면은 동봉한 예제의 실행 결과를 담고 있습니다. 편집 후에는 아래 명령을 사용하세요.

2. Windows x64에서 압축을 풀고 해당 폴더에서 PowerShell을 여세요.
   동봉된 실행기만으로 아래 명령을 실행할 수 있습니다.

   .\omnis.exe sim-circuit 같은계산.omni 겹친값 0b1 0b1
   .\omnis.exe sim-clock 같은계산.omni 같은계산.clock 같은계산.wave

   첫째 명령은 0b0을 출력합니다. 두 번째 명령에서 edge가 true인 세 줄만 보면
   차례대로 0b0, 0bX, 0b0입니다. X는 미확정, Z는 선을 구동하는 쪽이 없는 상태입니다.

3. 계산이 합쳐지는 위치를 볼 수 있습니다.

   .\omnis.exe explain-circuit 같은계산.omni 겹친값
   .\omnis.exe explain-clock 같은계산.omni 같은계산.clock
   .\omnis.exe trace-clock 같은계산.omni 같은계산.clock

   live는 출력까지 이어진 논리 연산 수입니다. 첫 번째는 0, 두 번째는 2입니다.
   groups에는 각 종류의 처리 횟수와 첫 사례가 있습니다. reuse는 기존 선을 사용한 경우입니다.
   origin의 path는 원문에 적힌 문장 번호입니다. 세 번째 명령에는 회로 파일의 줄과 원문 위치가 함께 나옵니다.

4. 회로 파일을 다시 검사합니다.

   .\omnis.exe verify-circuit 같은계산.omni 겹친값 두상태.v
   .\omnis.exe verify-clock 같은계산.omni 같은계산.clock 네상태.v
   .\omnis.exe gate-plan

   앞의 두 명령은 파일이 정확히 일치하면 OK를 출력합니다.
   마지막 명령은 옴니스가 생성한 규칙표를 출력합니다.
   실물 칩 제작이나 전기 특성 검증은 이 실습에 포함하지 않습니다.
"""


def inspect(w,create=False):
    if create:
        GUIDE.write_bytes(TEXT.encode("utf8"))
        copy_same(EXE,OUT/"omnis.exe")
    assert GUIDE.read_bytes()==TEXT.encode("utf8")
    inputs=w/"inputs"
    inputs.mkdir()
    for path in (GUIDE,PAGE,EXE,DEMO/SOURCE,DEMO/CLOCK,DEMO/WAVE):
        shutil.copyfile(path,inputs/path.name)
    cli(inputs,"build-circuit",SOURCE,"겹친값","두상태.v")
    cli(inputs,"build-clock",SOURCE,CLOCK,"네상태.v")
    files={p.name:p.read_bytes() for p in sorted(inputs.iterdir())}
    if create and not ZIP.exists():
        with ZipFile(ZIP,"x") as archive:
            for name,raw in files.items():
                archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),raw,compress_type=ZIP_DEFLATED)
    kit=w/"앱과 한글 예제"
    with ZipFile(ZIP) as archive:
        assert not archive.testzip() and sorted(files)==sorted(archive.namelist())
        for name,raw in files.items():
            assert archive.read(name)==raw
        archive.extractall(kit)
    proof=read(OUT/"explain.json")
    assert json.loads(cli(kit,"gate-plan"))==proof["plan"]
    assert cli(kit,"sim-circuit",SOURCE,"겹친값","0b1","0b1")=="0b0"
    states=map(json.loads,cli(kit,"sim-clock",SOURCE,CLOCK,WAVE).splitlines())
    assert [r["after"][0] for r in states if r["edge"]]==["0b0","0bX","0b0"]
    for mode,entry,file in [("circuit","겹친값","두상태.v"),("clock",CLOCK,"네상태.v")]:
        assert cli(kit,"verify-"+mode,SOURCE,entry,file)=="OK"
        assert proof["reports"][mode]==json.loads(cli(kit,"explain-"+mode,SOURCE,entry))
        assert json.loads(cli(kit,"trace-"+mode,SOURCE,entry))["sha256"]==digest(kit/file)
        assert proof["reports"][mode]["sha256"]==digest(kit/file)
    return dict(archive=digest(ZIP),files={name:digest(kit/name) for name in files},commands=9)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=inspect(Path(d),"--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(OUT/"package.json",result)
    assert result==read(OUT/"package.json")
    print("PASS",result["commands"],len(result["files"]),ZIP.stat().st_size)
