"""A reproducible offline practice kit. No model or scored 111 project in the editable folder."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from trial_basis import ROOT, OUT, BUILD, previous, digest, assembler, read, driver
from test_basis import command

DEMO=previous.BASE/"2"
REQUEST=read(previous.SUITE)["cases"][2]["steps"][0]["request"]
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_수량표현_Windows-x64.zip"
PAGE=OUT/"OMNIS_수량표현.html"
ENTRIES=("앱::하천견적","앱::해안견적")


def guide():
    return f"""옴니스 2-3-1-111 · 요청한 수량만 바꾸기

1. OMNIS_수량표현.html을 열면 새 16개 프로젝트의 실험 결과가 나옵니다.
   상단에서 요청 종류를 바꿔 보세요. 아래 번호는 요청별로 어느 단계까지 갔는지 보여 줍니다.
   실험 기록은 인터넷이나 모델 없이 열립니다. 모델 파일은 들어 있지 않습니다.

2. 별도 실습은 이전 회차에서 잘 안 됐던 예제 하나입니다.
   Windows x64로 압축을 풀고 그 폴더에서 PowerShell 7과 Python 3.11 이상을 사용합니다.
   수량 표현 판독은 옴니스, 파일 전달과 여러 검사 도구 연결은 Python이 맡습니다.
   이 실습에서는 모델 없이 판독과 저장 절차를 직접 확인합니다.

   $q = '{REQUEST}'
   $r = python -B -X utf8 omnis_anchors.py 실습 $q --json | ConvertFrom-Json
   $r.evidence.request.results | Format-Table text
   $r.review.plan.changes | Format-Table alias, function, literalPath, old, new

   바뀔 항목은 가온의 환산 함수 안에 있는 750 한 곳입니다.
   하천과 해안의 기존 결과가 같아서 둘 다 검사해야 합니다.

3. 확인한 변경을 새 폴더에 저장하는 명령입니다.

   python -B -X utf8 omnis_anchors.py 실습 $q --expect $r.proof.key --out 사본

   이미 사본이 있으면 새 이름을 지정하세요. 요청이나 판본이 달라지면 새 검토가 필요합니다.
   원본과 사본의 두 사용처를 각각 실행해 보세요.

   .\\omnis.exe build 실습/program.omni 원본.obc --lock 실습/omnis.lock --library 실습/unit0.ons --library 실습/unit1.ons
   .\\omnis.exe run 원본.obc 앱::하천견적 --arg 2 --arg 3
   .\\omnis.exe run 원본.obc 앱::해안견적 --arg 2 --arg 3
   .\\omnis.exe run 사본/program.obc 앱::하천견적 --arg 2 --arg 3
   .\\omnis.exe run 사본/program.obc 앱::해안견적 --arg 2 --arg 3

   첫 빌드에서는 원본.obc를 새로 만듭니다. 이미 만든 경우에는 실행 명령만 사용하세요.
   시료 2개, 분석 3회일 때 원본은 둘 다 9750입니다.
   하천만 회당 40ml씩 총 120ml 줄어서 9630이고 해안은 9750으로 유지됩니다.
   실습은 등록된 두 수량의 정수 계산만 지원합니다.
"""


def bundle():
    data=assembler.files(BUILD)
    assert all((BUILD/k).read_bytes()==v for k,v in data.items())
    data.update({"실습/"+p.name:p.read_bytes() for p in DEMO.iterdir() if p.is_file()})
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
    def run(*args):
        result=subprocess.run([kit/"omnis.exe",*args],cwd=kit,capture_output=True,timeout=60,
                              env=dict(os.environ,PATH=""),stdin=subprocess.DEVNULL)
        assert result.returncode==0 and not result.stderr,result.stderr
        return result.stdout.decode().strip()
    def values(image):
        return [int(run("run",image,name,"--arg","2","--arg","3")) for name in ENTRIES]
    source=kit/"실습"
    dest=kit/"사본"
    before=command(source,REQUEST,kit=kit)
    assert before["status"]=="review" and before["intent"]["rule"]==3
    assert [x["text"] for x in before["evidence"]["request"]["results"]]==["하천","분석할 때마다","750ml","710ml"]
    opts=("--expect",before["proof"]["key"],"--out",dest)
    invalid=command(source,REQUEST.replace("710ml","700ml"),*opts,kit=kit)
    assert invalid["status"]=="error" and not dest.exists()
    after=command(source,REQUEST,*opts,kit=kit)
    assert after["status"]=="saved" and before["review"]==after["review"] and after["review"]["checksPassed"]
    assert command(source,REQUEST,*opts,kit=kit)["status"]=="error"
    run("build","실습/program.omni","원본.obc","--lock","실습/omnis.lock",
        "--library","실습/unit0.ons","--library","실습/unit1.ons")
    original=values("원본.obc")
    saved=values("사본/program.obc")
    assert original==[9750,9750] and saved==[9630,9750]
    assert {p.name:p.read_bytes() for p in source.iterdir()}=={p.name:p.read_bytes() for p in DEMO.iterdir()}
    assert digest(dest/"program.obc")==after["review"]["plan"]["imageSha256"]
    return dict(archive=digest(ZIP),entries=len(raw),unchanged=True,before=original,after=saved,
                changedRequestBlocked=True,overwriteBlocked=True,review=digest(dest/"program.obc"))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--record" in sys.argv:
        prepare()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=inspect(Path(d))
    if "--record" in sys.argv:
        driver.sealed(OUT/"package.json",result)
    assert result==read(OUT/"package.json")
    print(result)
