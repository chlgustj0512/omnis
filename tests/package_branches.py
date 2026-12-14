"""Verify an extracted board kit, including its own Omnis address implementation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json, sys
from build_branches import ROOT,BASE,BIN,DEST,digest,combined,execute
from check_branches import SAMPLE,driver,read

ZIP=BASE/"OMNIS_조건이동_Windows-x64.zip"
REPORT=BASE/"kit.json"
HELP=r"""옴니스 시험 보드 · 10-2-2-9 조건에 따라 건너뛰기

압축을 푼 뒤 PowerShell 7에서 다음 명령을 한 줄씩 실행합니다.
Windows x64판이며 대상 프로세서의 동작을 소프트웨어로 모사하는 시험 보드입니다.

.\omnis.exe go 연속득점.omni
.\omnis.exe build 연속득점.omni 점수.elf --rv64
.\omnis.exe verify-rv64 점수.elf 연속득점.omni
.\omnis.exe run-rv64 점수.elf --stats

결과는 140입니다. 같은 경로에 이미 점수.elf가 있다면 새 이름을 사용하세요.
조건에 따라 어디로 갈 수 있는지 아래 명령으로 확인합니다.

(.\omnis.exe explain-rv64 연속득점.omni | ConvertFrom-Json).instructions | Where-Object form -eq B | Format-Table pc,test,next,target,skippedWords

pc는 현재 위치입니다. 조건이 맞으면 target으로 가고, 맞지 않으면 next로 갑니다.
same은 같음, different는 다름, atLeast는 왼쪽이 오른쪽 이상인 경우입니다.
skippedWords는 조건이 맞을 때 건너뛰는 명령 수입니다.
명령은 32개씩 표시합니다. 다음 쪽은 explain-rv64 뒤에 --page 2를 붙여 확인합니다.

주소 계산기를 옴니스 원문에서 다시 만들고 독립 실행할 수도 있습니다.

.\omnis.exe build 전체주소.omni 새주소.obc
.\omnis.exe run 새주소.obc 주소::연결표 --arg 64 --arg '[0,40,0,1,4,16,2,8,20,3,12,32]'

입력은 전체 크기와 여러 연결입니다. 연결 한 개는 종류, 출발 위치, 도착 위치 순서입니다.
종류 0은 무조건 이동, 1은 같음, 2는 다름, 3은 이상입니다.
결과 [0, 0, 1, 5, -40, 12, 12, 20]의 앞 네 개는 조건 부호이고 뒤 네 개는 이동 거리입니다.
"""


def check(record=False):
    if record and not (BASE/"omnis.exe").exists():
        (BASE/"omnis.exe").write_bytes(BIN.read_bytes())
    assert digest(BASE/"omnis.exe")==digest(BIN)
    parts={"omnis.exe":BIN.read_bytes(),"먼저읽기.txt":HELP.encode("utf-8-sig"),
           SAMPLE.name:SAMPLE.read_bytes(),"전체주소.omni":combined(),"전체주소.obc":(DEST/"relocation.obc").read_bytes()}
    if record and not ZIP.exists():
        with ZipFile(ZIP,"x") as z:
            for name,data in sorted(parts.items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),data,compress_type=ZIP_DEFLATED)
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        path=Path(d)/"옴니스 조건 이동"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(parts)
            assert all(z.read(n)==v for n,v in parts.items())
            z.extractall(path)
        binary=path/"omnis.exe"
        src=path/SAMPLE.name
        image=path/"점수.elf"
        assert execute(binary,"go",src)=="140"
        execute(binary,"build",src,image,"--rv64")
        assert execute(binary,"verify-rv64",image,src)=="140"
        assert digest(image)==read(BASE/"branches.json")["cases"][0]["sha"]
        stats=json.loads(execute(binary,"run-rv64",image,"--stats"))
        assert stats["value"]=="140"
        explanation=json.loads(execute(binary,"explain-rv64",src))
        head=[item for item in explanation["instructions"] if item["form"]=="B"]
        assert head and head==read(BASE/"branches.json")["cases"][0]["branches"][:len(head)]
        copy=path/"새주소.obc"
        execute(binary,"build",path/"전체주소.omni",copy)
        assert digest(copy)==digest(path/"전체주소.obc")
        vals=execute(binary,"run",copy,"주소::연결표","--arg",64,"--arg","[0,40,0,1,4,16,2,8,20,3,12,32]")
        assert vals=="성공([0, 0, 1, 5, -40, 12, 12, 20])"
    result=dict(binary=digest(BIN),zip=digest(ZIP),stats=stats,first=head[0],files=sorted(parts))
    if record:
        driver.sealed(REPORT,result)
    assert result==read(REPORT)
    return result


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv))
