"""Rebuild and exercise a portable, offline kit. All executable files come from this checkout."""
import subprocess
import shutil
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from check_board import (
    ROOT, OUT, BOARD, PROFILE, WAVE, RELEASE, COMB, CLOCK, LOCK, PACKAGE, LINK, prepare,
    cli, read, digest, driver, tempfile, Path, sys, json, text
)
from board_page import PAGE

ZIP = OUT / "OMNIS_두버튼_Windows-x64.zip"
PDF = ROOT / "output/pdf/OMNIS_두버튼_0.23-dev.pdf"
GUIDE = OUT / "먼저읽기.txt"
INSTRUCTIONS = """옴니스 15-1-3 · 두 버튼과 전광판

1   화면만 열어 보기
압축을 풀고 OMNIS_두버튼.html을 브라우저에서 엽니다. 인터넷 연결과 별도 설치 없이 사용할 수 있습니다.
파랑만 누름 → 파랑만 누름 → 둘 다 뗌 → 노랑만 누름 순서로 선택하면 1 대 1이 됩니다.
실습 화면은 함께 제공한 프로그램과 회로에서 미리 검산한 512가지 결과를 읽습니다.
소스를 바꾸어도 웹 화면의 표는 바뀌지 않습니다.

2   같은 소스로 계산하기
아래는 압축을 푼 폴더에서 PowerShell로 실행하는 예입니다. 실행 파일은 Windows x64용입니다.
실행에 Python, 외부 회로 도구, 별도 옴니스 설치가 필요하지 않습니다.

./omnis.exe go 두버튼.omni --lock 연결.lock --library 규칙.ons

전광판(파랑점수: 1, 노랑점수: 1, 대기중: 참)이 나옵니다. 마지막에 노랑을 누른 채라서 대기 중입니다.

3   버튼 입력 바꾸기
두버튼.wave의 복사본에서 마지막 두 줄의 두 입력을 0b1 0b1로 바꾸어 실험할 수 있습니다.
아래 명령은 원래 파형을 사용합니다. 마지막 after의 001, 001, 1이 두 점수와 대기 상태입니다.

./omnis.exe sim-clock 두버튼.omni 두버튼.clock 두버튼.wave --lock 연결.lock --library 규칙.ons
./omnis.exe map-clock 두버튼.omni 두버튼.clock --lock 연결.lock --library 규칙.ons

4   한쪽 점수만 계산하기
점수 6, 대기 해제, 내 버튼만 누른 경우입니다. 결과는 7입니다.

./omnis.exe sim-circuit 두버튼.omni 한쪽 0b110 0b0 0b1 0b0 --lock 연결.lock --library 규칙.ons
./omnis.exe netlist 두버튼.omni 한쪽 --lock 연결.lock --library 규칙.ons

5   회로 파일 확인과 새로 만들기
처음 두 명령은 제공한 회로 파일과 다시 계산한 내용이 같은지 검사합니다. 일치하면 OK가 나옵니다.
뒤의 두 명령은 새 파일을 만듭니다. 같은 이름의 파일이 이미 있으면 저장을 거절합니다.

./omnis.exe verify-clock 두버튼.omni 두버튼.clock 두버튼.v --lock 연결.lock --library 규칙.ons
./omnis.exe verify-circuit 두버튼.omni 한쪽 한쪽.v --lock 연결.lock --library 규칙.ons
./omnis.exe build-clock 두버튼.omni 두버튼.clock 새전광판.v --lock 연결.lock --library 규칙.ons
./omnis.exe build-circuit 두버튼.omni 한쪽 새로운점수.v --lock 연결.lock --library 규칙.ons

6   득점 규칙 바꾸기
두버튼.omni는 연결.lock에 고정된 규칙.ons를 읽습니다. 득점규칙.omni를 수정하면 아래처럼 새 꾸러미와
새 잠금 파일을 만든 뒤 새 파일 이름으로 실행하세요. 같은 옴니스 프로그램을 직접 수정할 때는 사본을 사용하세요.

./omnis.exe pack 새규칙.ons 득점규칙.omni
./omnis.exe lock 새연결.lock 새규칙.ons 규칙 심판
./omnis.exe go 두버튼.omni --lock 새연결.lock --library 새규칙.ons

각 .v 파일은 별도의 회로입니다. 모듈 이름이 같아 따로 검사합니다. 상태대조.omni는 전체 상태 검산에 쓰는 추가 함수로, 두버튼.omni와 함께 사용합니다. 이 실습은 공정이 정해지기 전의 논리 동작을 확인합니다. 실제 제조와 전압, 배선, 시간 여유를 검증하지 않았습니다.
"""


def files(w):
    folder = w/"kit"
    folder.mkdir()
    prepare(folder, RELEASE)
    record = read(OUT/"distribution.json")
    for k,v in record["files"].items():
        assert digest(folder/k) == v
    for file in (GUIDE, PDF, PAGE):
        shutil.copyfile(file,folder / file.name)
    return {f.name:f.read_bytes() for f in sorted(folder.iterdir())}


def inspect(w, build=False):
    if build:
        GUIDE.write_bytes(INSTRUCTIONS.encode())
    content = files(w)
    if build:
        with ZipFile(ZIP,"w") as archive:
            for name,data in content.items():
                archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),data,compress_type=ZIP_DEFLATED)
    dest = w/"새 실습 폴더"
    with ZipFile(ZIP) as z:
        assert z.testzip() is None and sorted(z.namelist()) == sorted(content)
        for name,data in content.items():
            assert z.read(name) == data
        z.extractall(dest)
    assert GUIDE.read_bytes() == INSTRUCTIONS.encode()
    results = []
    for line in INSTRUCTIONS.splitlines():
        if not line.startswith("./omnis.exe "):
            continue
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",line],
                         cwd=dest,capture_output=True,timeout=40)
        assert not p.returncode and not p.stderr,(line,p.stderr.decode()[:350])
        results.append(p.stdout.decode().strip())
    assert len(results)==12 and results[0]==results[11]==text([1,1,1])
    record=read(OUT/"distribution.json")
    assert list(map(json.loads,results[1].splitlines()))==record["sample"]
    assert json.loads(results[2])==record["clock"] and results[3]=="7"
    assert json.loads(results[4])==record["net"] and results[5:7]==["OK","OK"]
    assert (dest/"새전광판.v").read_bytes()==content[CLOCK] and (dest/"새로운점수.v").read_bytes()==content[COMB]
    assert (dest/"새규칙.ons").read_bytes()==content[PACKAGE] and (dest/"새연결.lock").read_bytes()==content[LOCK]
    edited = (dest/WAVE).read_text("utf8").splitlines()
    edited[-2:]=[s.replace("0b0 0b1","0b1 0b1") for s in edited[-2:]]
    (dest/"마지막동시.wave").write_text("\n".join(edited),"utf8")
    rows = cli(dest,"sim-clock",BOARD,PROFILE,"마지막동시.wave",*LINK).splitlines()
    assert json.loads(rows[-1])["after"] == ["0b001","0b000","0b1"]
    assert all((dest/k).read_bytes()==v for k,v in content.items())
    return dict(archive=digest(ZIP), files={k:digest(dest/k) for k in content}, commands=len(results), changedWave=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=inspect(Path(d),"--build" in sys.argv)
    driver.sealed(OUT/"package.json",result)
    print("PASS",result["archive"],result["commands"])
