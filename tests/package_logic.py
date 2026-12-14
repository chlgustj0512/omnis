"""Recreate the standalone distribution and re-run both traces after unpacking."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from check_logic import ROOT, OUT, EXE, cli, driver, prepare, digest, read, BOARD, LINK, COMB, CLOCK, PROFILE
from logic_page import PAGE

ZIP = OUT / "OMNIS_회로추적_Windows-x64.zip"
GUIDE = OUT / "먼저읽기.txt"
GUIDE_TEXT = """옴니스 15-1-4 · 회로 한 줄 따라가기

1. 화면에서 확인하기

OMNIS_회로추적.html을 열면 인터넷 연결 없이 실습할 수 있습니다. 처음에는 파랑만 눌려 있습니다.
‘한 박자 진행’을 두 번 눌러 보세요. 파랑은 1점을 얻고, 누른 채로 있어도 더 올라가지 않습니다.
다시 점수를 얻으려면 ‘파랑’을 꺼서 두 버튼을 모두 뗀 뒤 한 박자 진행하세요.

‘두 점수 기억하기’에서 97줄을 누르면 다음 파랑 점수를 만드는 세 신호가 보입니다.
n44를 누르고 그 입력들을 따라가면 결정을 내린 옴니스 원문을 찾을 수 있습니다.
‘파랑 한쪽 계산’은 이전 점수와 버튼 상태를 받아 한쪽 점수만 계산합니다.

실습 화면은 이 배포판의 두버튼 회로 2개를 담고 있습니다. 0과 1로 정해진 입력을 다룹니다.
파일을 수정해도 화면 내용은 자동 갱신되지 않습니다.

2. 직접 실행하기

Windows x64 환경에서 압축을 푼 폴더의 PowerShell로 실행할 수 있습니다.
실행에는 동봉된 omnis.exe와 예제 파일만 필요합니다.

./omnis.exe go 두버튼.omni --lock 연결.lock --library 규칙.ons
./omnis.exe trace-clock 두버튼.omni 두버튼.clock --lock 연결.lock --library 규칙.ons
./omnis.exe trace-circuit 두버튼.omni 한쪽 --lock 연결.lock --library 규칙.ons

첫 명령의 결과는 전광판(파랑점수: 1, 노랑점수: 1, 대기중: 참)입니다.
아래 두 명령은 회로 줄마다 대응하는 원문 위치를 보여 줍니다.
clock.json과 circuit.json은 각각 같은 명령의 결과를 읽기 좋게 보관한 파일입니다.
origin이 null이면 출력기의 공통 구조입니다. 입력과 상태 칸은 선언으로 연결됩니다.
규칙.ons는 득점규칙.omni로 만든 꾸러미입니다. 원문 위치는 꾸러미 번호와 문장 번호로도 찾을 수 있습니다.

3. 이전에 만들어 둔 회로와 대조하기

./omnis.exe verify-circuit 두버튼.omni 한쪽 한쪽.v --lock 연결.lock --library 규칙.ons
./omnis.exe verify-clock 두버튼.omni 두버튼.clock 두버튼.v --lock 연결.lock --library 규칙.ons

각각 OK이면 옴니스가 다시 생성한 회로 파일과 같습니다.
회로 파일은 각각 독립된 예시입니다. 실제 칩의 전기 성능이나 제작 가능성을 판정하지 않습니다.
"""


def content(w):
    w.mkdir()
    prepare(w, EXE)
    for file in (GUIDE, PAGE):
        shutil.copyfile(file, w/file.name)
    for key, chart in read(OUT/"traces.json").items():
        (w/(key+".json")).write_text(json.dumps(chart, indent=2, ensure_ascii=False)+"\n", "utf8", newline="\n")
    return {p.name: p.read_bytes() for p in sorted(w.iterdir())}


def inspect(w, create=False):
    if create:
        GUIDE.write_bytes(GUIDE_TEXT.encode())
    assert GUIDE.read_bytes() == GUIDE_TEXT.encode()
    files = content(w/"inputs")
    if create and not ZIP.exists():
        with ZipFile(ZIP, "x") as archive:
            for name, raw in files.items():
                archive.writestr(ZipInfo(name, (2026, 12, 13, 0, 0, 0)), raw, compress_type=ZIP_DEFLATED)
    kit = w/"회로 실습 폴더"
    with ZipFile(ZIP) as archive:
        assert not archive.testzip() and sorted(files) == sorted(archive.namelist())
        for name, raw in files.items():
            assert raw == archive.read(name)
        archive.extractall(kit)
    assert list(kit.glob("*.exe")) == [kit/"omnis.exe"] and not list(kit.glob("*.obc"))
    assert cli(kit, "go", BOARD, *LINK) == "전광판(파랑점수: 1, 노랑점수: 1, 대기중: 참)"
    for kind, entry, file in (("circuit", "한쪽", COMB), ("clock", PROFILE, CLOCK)):
        chart = json.loads(cli(kit, "trace-"+kind, BOARD, entry, *LINK))
        assert chart == read(kit/(kind+".json"))
        assert cli(kit, "verify-"+kind, BOARD, entry, file, *LINK) == "OK"
        assert chart["sha256"] == digest(kit/file)
        if kind == "clock":
            assert "n44" in chart["lines"][96]["text"]
    return dict(archive=digest(ZIP), files={name:digest(kit/name) for name in files}, commands=5)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        record = inspect(Path(d), "--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(OUT/"package.json", record)
    assert record == read(OUT/"package.json")
    print("PASS", record["commands"], len(record["files"]), ZIP.stat().st_size)
