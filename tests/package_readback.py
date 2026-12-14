"""Extract an offline Windows example and run its instructions with PATH empty."""
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from check_board import prepare, BOARD, LINK, CLOCK, PROFILE, WAVE, COMB, bits
from check_readback import ROOT, OUT, EXE, driver, cli, read, digest, copy_same

GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_연결실행_Windows-x64.zip"
TEXT=r"""옴니스 15-1-7 · 연결한 규칙을 두 번 읽는 비용 줄이기

압축을 모두 풀고 이 폴더에서 PowerShell을 열어 아래 명령을 한 줄씩 실행하세요.
컴퓨터에 옴니스나 별도 개발 도구를 설치할 필요가 없습니다.

1. 두 버튼 게임을 끝까지 실행합니다.

.\omnis.exe go 두버튼.omni --lock 연결.lock --library 규칙.ons

파랑점수와 노랑점수가 1이고 대기중이 참이면 정상입니다.
두버튼.omni는 전광판 동작, 득점규칙.omni는 버튼을 눌렀을 때 점수가 오르는 조건입니다.
규칙.ons는 이번에 연결한 득점규칙의 고정 판본입니다. 연결.lock이 그 판본을 지정합니다.

2. 처음 한 번만 아래 명령으로 실행용 파일을 만드세요.
이미 같은 이름의 파일이 있다면 새 이름을 사용하세요.

.\omnis.exe build 두버튼.omni 결과.obc --stats --lock 연결.lock --library 규칙.ons
.\omnis.exe run 결과.obc

wordReads 41은 문장을 새로 읽은 횟수입니다.
linkedScanReuses 15는 패키지에서 확인한 15개 문장의 낱말 정보를 다시 썼다는 뜻입니다.
linkedScanDiscards 0은 쓸 수 없어서 버린 문장이 없다는 뜻입니다.
linkedScanPeakBytes 30946은 보관 중이던 묶음의 최대 바이트 수입니다.
다음 실행까지 보관하지 않습니다. 각 실행에서 판본과 이름, 자료형을 다시 확인합니다.

3. 버튼을 계속 누른 경우를 확인합니다.

.\omnis.exe sim-clock 두버튼.omni 두버튼.clock 두버튼.wave --lock 연결.lock --library 규칙.ons
.\omnis.exe verify-clock 두버튼.omni 두버튼.clock 두버튼.v --lock 연결.lock --library 규칙.ons
.\omnis.exe verify-circuit 두버튼.omni 한쪽 한쪽.v --lock 연결.lock --library 규칙.ons

첫 명령의 edge가 true인 행에서 파랑 점수는 0, 1, 1, 1, 1 순서입니다.
버튼을 누르고 있으면 점수가 다시 오르지 않습니다. 뒤의 두 명령은 OK를 출력합니다.
이 예제는 프로그램과 회로 파일을 검사합니다. 실물 반도체는 시험하지 않았습니다.
"""


def inspect(w,create=False):
    inputs=w/"inputs"
    inputs.mkdir()
    prepare(inputs,EXE)
    (inputs/GUIDE.name).write_bytes(TEXT.encode())
    if create:
        copy_same(inputs/GUIDE.name,GUIDE)
        copy_same(EXE,OUT/"omnis.exe")
    assert GUIDE.read_bytes()==TEXT.encode()
    files={p.name:p.read_bytes() for p in sorted(inputs.iterdir())}
    if create and not ZIP.exists():
        with ZipFile(ZIP,"x") as archive:
            for name,raw in files.items():
                archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),raw,compress_type=ZIP_DEFLATED)
    kit=w/"독립 전광판"
    with ZipFile(ZIP) as archive:
        assert archive.testzip() is None and sorted(files)==sorted(archive.namelist())
        for name,raw in files.items():
            assert archive.read(name)==raw
        archive.extractall(kit)
    proof=read(OUT/"replay.json")["board"]
    assert cli(kit,"go",BOARD,*LINK)==proof["output"]
    stats=json.loads(cli(kit,"build",BOARD,"결과.obc","--stats",*LINK))
    assert all(stats[k]==v for k,v in proof["stats"]["normal"].items())
    assert digest(kit/"결과.obc")==proof["sha256"]
    assert cli(kit,"run","결과.obc")==proof["output"]
    states=[json.loads(s) for s in cli(kit,"sim-clock",BOARD,PROFILE,WAVE,*LINK).splitlines()]
    assert [s["after"] for s in states if s["edge"]]==[bits(v) for v in
        [[0,0,0],[1,0,1],[1,0,1],[1,0,0],[1,1,1]]]
    for kind,target,file in [("clock",PROFILE,CLOCK),("circuit","한쪽",COMB)]:
        assert cli(kit,"verify-"+kind,BOARD,target,file,*LINK)=="OK"
        assert digest(kit/file)==read(OUT/"traces.json")[kind]["sha256"]
    return dict(archive=digest(ZIP),files={name:digest(kit/name) for name in files},commands=6)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=inspect(Path(d),"--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(OUT/"package.json",result)
    assert read(OUT/"package.json")==result
    print("PASS",result["commands"],len(result["files"]),ZIP.stat().st_size)
