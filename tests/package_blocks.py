"""A local walkthrough of compiler output, including paths and omitted helpers."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import sys,json
from build_blocks import ROOT,BASE,BIN,DEST,PARENT,SOURCE,combined,digest,execute
from check_encoding import SAMPLE,read,driver

TEMPLATE=Path(__file__).with_name("blocks.html")
VIEW=BASE/"OMNIS_계산경로.html"
ZIP=BASE/"OMNIS_계산경로_Windows-x64.zip"
REPORT=BASE/"kit.json"
GUIDE=r"""옴니스 · 계산에 필요한 코드 찾기

OMNIS_계산경로.html은 컴파일러의 출력과 독립 실행 검사 결과를 담은 오프라인 화면입니다.
위에서 프로그램과 방식을 고르고, 아래에서 번호를 눌러 포함된 이유를 확인하세요.

Windows x64 PowerShell에서 옴니스로 프로그램과 계산기를 실행하는 방법입니다.

.\omnis.exe go 연속득점.omni
.\omnis.exe build 연속득점.omni 점수.elf --rv64 --exact-opt
.\omnis.exe verify-rv64 점수.elf 연속득점.omni --exact-opt
.\omnis.exe run-rv64 점수.elf --stats

점수는 140입니다. 점수.elf는 OM-RV1 시험 보드용입니다.
출력 파일이 이미 있으면 다른 이름을 사용하세요.
구간별 정보는 다음 명령으로 확인합니다.

$report = .\omnis.exe explain-rv64 연속득점.omni --exact-opt | ConvertFrom-Json
$report.helpers.rows | Format-Table number,label,root,parent,start,end,bytesBefore

옴니스로 작성한 경로 계산기도 직접 시험할 수 있습니다.
.\omnis.exe run 전체주소.obc 주소::경로표 --arg '[1]' --arg '[[3],[4],[1],[]]'
.\omnis.exe run 전체주소.obc 주소::구간표 --arg 44 --arg '[1,3,4,5]' --arg '[1]' --arg '[[3],[4],[1],[]]'

첫 번째는 1번에서 출발합니다. 1번에서 3번으로, 3번에서 다시 1번으로 이어집니다.
2번에서 4번으로 갈 수 있지만 그 둘은 출발점과 연결되지 않습니다.
결과 [1, 0, 1, 0]에서 0은 제외, 자기 번호는 시작점, 그 외 번호는 처음 찾아온 곳을 가리킵니다.
두 번째는 같은 경로에 구간별 명령 개수까지 줍니다. 끝 위치 [48, 48, 64, 64]가 뒤에 붙습니다.
제외한 구간은 위치가 늘지 않습니다.
"""


def render():
    records=read(BASE/"graphs.json")["cases"]
    text=json.dumps(records,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__CASES__",text).encode()


def check(record=False):
    payload={VIEW.name:render(),"먼저읽기.txt":GUIDE.encode(),"omnis.exe":BIN.read_bytes(),
             SAMPLE.name:SAMPLE.read_bytes(),"전체주소.omni":combined(),
             "전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    if record:
        if not VIEW.exists():
            VIEW.write_bytes(payload[VIEW.name])
        if not ZIP.exists():
            with ZipFile(ZIP,"x") as z:
                for name,v in sorted(payload.items()):
                    z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),v,compress_type=ZIP_DEFLATED)
    assert VIEW.read_bytes()==payload[VIEW.name]
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)/"옴니스 계산 경로"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(payload)
            assert all(z.read(k)==v for k,v in payload.items())
            z.extractall(w)
        tool=w/"omnis.exe"
        s=w/SAMPLE.name
        assert execute(tool,"go",s)=="140"
        execute(tool,"build",s,w/"score.elf","--rv64","--exact-opt")
        assert execute(tool,"verify-rv64",w/"score.elf",s,"--exact-opt")=="140"
        stats=json.loads(execute(tool,"run-rv64",w/"score.elf","--stats"))
        assert stats["value"]=="140"
        execute(tool,"build",w/"전체주소.omni",w/"copy.obc")
        assert digest(w/"copy.obc")==digest(w/"전체주소.obc")
        args=["--arg","[1]","--arg","[[3],[4],[1],[]]"]
        assert execute(tool,"run",w/"전체주소.obc","주소::경로표",*args)=="성공([1, 0, 1, 0])"
        assert execute(tool,"run",w/"전체주소.obc","주소::구간표","--arg",44,"--arg","[1,3,4,5]",
                       *args)=="성공([1, 0, 1, 0, 48, 48, 64, 64])"
        doc=json.loads(execute(tool,"explain-rv64",s,"--exact-opt"))
        row,=[r for r in read(BASE/"graphs.json")["cases"] if r["name"]=="score" and r["mode"]=="--exact-opt"]
        assert doc["helpers"]["rows"]==row["graph"]["rows"]
    result=dict(binary=digest(BIN),zip=digest(ZIP),page=digest(VIEW),files=sorted(payload),stats=stats)
    if record:
        driver.sealed(REPORT,result)
    assert read(REPORT)==result
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv))
