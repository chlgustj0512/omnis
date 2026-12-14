"""A reproducible offline practice kit. No model or scored 113 project in the editable folder."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from trial_qualifier import ROOT,OUT,BUILD,SRC,assembler,digest,driver,read
from page_qualifier import PAGE
import demo_qualifier as demo

GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_적용범위_Windows-x64.zip"


def guide():
    return """옴니스 2-3-1-113 · 마이크 대수만 바꿀까, 대여 일수도 곱할까?

1. OMNIS_적용범위.html을 열면 실제 비교 결과가 보입니다.
   '마이크 대여 실습'에서 대수와 일수를 바꿔 두 요청의 차이를 확인하세요.
   인터넷이나 별도 설치 없이 열립니다. 화면의 금액은 미리 실행한 옴니스의 계산 결과입니다.

2. 실제 사본도 만들어 볼 수 있습니다.
   압축을 푼 폴더에서 Windows x64와 Python 3.11 이상, PowerShell을 사용합니다.
   모델은 포함하지 않습니다. 원문 판독과 편집기의 승인·저장 절차를 연습할 수 있습니다.
   실습 폴더는 예전 개발용 사례입니다. 18개 평가 과제와는 별개입니다.

   $q = '녹음은 대여 일수와 관계없이 마이크 한 대당 1010원에서 970원으로 내려 줘.'
   $r = python -B -X utf8 omnis_anchors.py 실습 $q --json | ConvertFrom-Json
   $r.evidence.condition | Format-List active,ignored
   $r.review.plan.changes | Format-Table alias,function,old,new

   active는 적용 구절, ignored는 무관하다고 지정한 구절입니다.
   이 경우 '마이크 한 대당'이 적용되고 '대여 일수와 관계없이'는 일수를 곱하지 말라는 뜻입니다.
   검토한 조건대로 새 폴더에 사본을 만드는 명령입니다.

   python -B -X utf8 omnis_anchors.py 실습 $q --expect $r.proof.key --out 사본

   같은 명령을 다시 실행하면 이미 만든 사본을 덮어쓰지 않습니다.
   요청이나 원본이 달라지면 새 검토가 필요합니다.

3. 마이크 2대와 대여 3일을 적용합니다.

   .\\omnis.exe build 실습/program.omni 원본.obc --lock 실습/omnis.lock --library 실습/unit0.ons --library 실습/unit1.ons
   .\\omnis.exe run 원본.obc 앱::녹음견적 --arg 2 --arg 3
   .\\omnis.exe run 사본/program.obc 앱::녹음견적 --arg 2 --arg 3
   .\\omnis.exe run 사본/program.obc 앱::방송견적 --arg 2 --arg 3

   변경 대상은 전체 견적을 구성하는 한 항목입니다. 원래 두 견적은 모두 13,130원입니다.
   사본에서 녹음은 40원씩 두 번 줄어 13,050원이 됩니다. 방송은 13,130원입니다.
   '녹음은 마이크 한 대당 하루마다 1010원에서 970원으로 내려 줘.'는 별도 요청입니다.
   이때는 40원씩 여섯 번 줄어 12,890원이 됩니다.
"""


def bundle():
    data=assembler.files(BUILD)
    assert all((BUILD/k).read_bytes()==v for k,v in data.items())
    data.update({"실습/"+p.name:p.read_bytes() for p in demo.DEMO.iterdir() if p.is_file()})
    data.update({GUIDE.name:guide().encode(),PAGE.name:PAGE.read_bytes()})
    return data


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
    result=demo.collect(kit/"실습",kit,w)
    assert result==read(demo.DEST)
    assert result["grid"][7]==dict(x=2,y=3,amount=[13130,13050,12890])
    assert all((kit/"실습"/p.name).read_bytes()==p.read_bytes() for p in demo.DEMO.iterdir() if p.is_file())
    return dict(zip=digest(ZIP),files=sorted(raw),demo=digest(demo.DEST),executed=result["evaluations"])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    prepare()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=inspect(Path(d))
    driver.sealed(OUT/"package.json",data)
    print(data)
