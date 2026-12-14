"""A reproducible offline practice kit. No model or scored 112 project in the editable folder."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from trial_quote import ROOT,OUT,BUILD,SRC,assembler,digest,driver,read
from page_quote import PAGE

GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_인용검사_Windows-x64.zip"


def guide():
    return """옴니스 2-3-1-112 · 원문 인용을 어떻게 확인하나요?

1. 실험 기록
   OMNIS_인용검사.html을 열면 두 편집 방식의 완료 건수와 성공 한 건당 비용이 나옵니다.
   요청 번호를 눌러 첫 선택과 실제 재응답을 보세요. 밑줄은 검사를 통과한 인용입니다.
   이 파일은 네트워크나 별도 설치 없이 브라우저에서 열립니다.

2. 직접 확인
   Windows x64에서 압축을 푼 폴더에 PowerShell을 열고 아래 네 줄을 실행합니다.
   원문은 네 경우 모두 '마이크 한 대당 하루마다'입니다.

   .\\omnis.exe run 실습.obc 표현::실습 --arg 1
   .\\omnis.exe run 실습.obc 표현::실습 --arg 2
   .\\omnis.exe run 실습.obc 표현::실습 --arg 3
   .\\omnis.exe run 실습.obc 표현::실습 --arg 4

   1번은 두 구절을 순서대로 인용하고 둘을 곱한다고 답합니다. 인용이 일치합니다.
   2번은 하루마다를 빼먹었습니다. 3번은 순서가 바뀌었습니다.
   4번은 인용은 맞지만 수량 한 가지만 적용한다고 답했습니다. 2~4번은 보류합니다.

3. 원리
   마이크를 두 대씩 사흘 빌리면 단가를 여섯 번 적용합니다.
   하루마다가 빠지면 두 번만 적용하므로 뜻이 달라집니다.
   실습.omni의 6번은 실험에 쓴 인용 검사이고 7번은 설명을 위한 네 예시입니다.
   원하면 실습.omni를 별도 이름으로 복사해 바꾼 뒤 새 파일로 빌드할 수 있습니다.

   .\\omnis.exe build 실습.omni 재빌드.obc
   .\\omnis.exe run 재빌드.obc 표현::실습 --arg 1

   실습은 인용을 확인하는 부분만 실행합니다. 모델을 부르거나 실제 프로그램을 수정하지 않습니다.
   인용이 맞아도 저장하려면 사용처와 판본, 편집기의 독립 판정과 동작 검사까지 통과해야 합니다.
"""


def bundle():
    code=(BUILD/"인용검사.omni").read_bytes().rstrip()+b"\n\n"+(SRC/"실습.omni").read_bytes()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        src=Path(d)/"실습.omni"
        src.write_bytes(code)
        exe=assembler.EXE
        image=src.with_suffix(".obc")
        subprocess.run([exe,"build",src,image],check=True,capture_output=True,timeout=60)
        return dict([(src.name,code),(image.name,image.read_bytes()),(exe.name,exe.read_bytes()),
                     (GUIDE.name,guide().encode()),(PAGE.name,PAGE.read_bytes())])


def prepare():
    data=bundle()
    if not GUIDE.exists():
        GUIDE.write_bytes(data[GUIDE.name])
    if not ZIP.exists():
        with ZipFile(ZIP,"x") as archive:
            for name,raw in sorted(data.items()):
                archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),raw,compress_type=ZIP_DEFLATED)


def inspect(w):
    raw=bundle()
    assert GUIDE.read_bytes()==raw[GUIDE.name]
    kit=w/"옴니스 실습"
    with ZipFile(ZIP) as archive:
        assert sorted(archive.namelist())==sorted(raw) and archive.testzip() is None
        assert all(archive.read(name)==content for name,content in raw.items())
        archive.extractall(kit)
    def run(*args):
        result=subprocess.run([kit/"omnis.exe",*args],cwd=kit,capture_output=True,timeout=60,
                              env=dict(os.environ,PATH=""),stdin=subprocess.DEVNULL)
        assert result.returncode==0 and not result.stderr,result.stderr
        return result.stdout.decode().strip()
    run("build","실습.omni","재빌드.obc")
    assert digest(kit/"재빌드.obc")==digest(kit/"실습.obc")
    answers=[run("run","실습.obc","표현::실습","--arg",str(i)) for i in range(1,5)]
    assert "인용 일치" in answers[0] and all("보류" in a for a in answers[1:])
    assert run("run","재빌드.obc","표현::실습","--arg","1")==answers[0]
    return dict(zip=digest(ZIP),answers=answers,files=sorted(raw),rebuilt=True)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    prepare()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=inspect(Path(d))
    driver.sealed(OUT/"package.json",data)
    print(data)
