"""Reproduce and test exactly the Windows guide, including refusal without publication."""
from trial_callflow import *
import package_rebind as kit
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess

GUIDE=OUT/"먼저읽기.txt"
PDF=ROOT/"output/pdf/OMNIS_호출추적_0.23-dev.pdf"
ARCHIVE=OUT/"OMNIS_호출추적_Windows-x64.zip"
SAMPLE=OUT/"호출실습"
BLOCK=OUT/"공통실습"
def commands():
    return ["$q = '"+Q+"'",
        "$a = @('--project', '호출실습', '--request', $q)",
        "$p = python -I -X utf8 ./omnis_checked_flow.py @a | ConvertFrom-Json",
        "$p.calculation | ConvertTo-Json -Depth 4",
        "python -I -X utf8 ./omnis_checked_flow.py @a --expect $p.copyKey --out 새수강료",
        "./omnis.exe run 새수강료/program.obc 앱::비교 --arg 8",
        "python -I -X utf8 ./omnis_checked_flow.py --project 공통실습 --request $q"]
def guide():
    lines=commands()
    return ("""26. 여러 함수로 나뉜 금액 추적하기    |    OMNIS_호출추적_0.23-dev.pdf

Windows x64에서 압축을 푼 뒤 그 폴더에서 PowerShell 7을 열어 실행합니다.
Python 3.11 이상과 포함된 옴니스 실행기를 사용합니다. 인터넷과 AI 모델은 필요 없습니다.
이 명령은 용어가 등록된 프로젝트에서 규칙으로 처리하는 선택 기능입니다.

A. 첫 네 줄로 검토합니다. 아직 파일을 저장하지 않습니다.

    """+"\n    ".join(lines[:4])+"""

참가비가 도우미 함수를 부릅니다. 원래 9인 수강단가(rate)만 14로 바뀌고,
등록비(fixed)는 9, 수량의 제곱에 곱하는 값(square)은 0이어야 합니다.
그대로 승인할 때만 같은 창에서 다음 두 줄을 실행하세요.

    """+"\n    ".join(lines[4:6])+"""

8명일 때 정규반과 체험반 요금이 순서대로 [121, 81]이면 성공입니다.
기존 폴더에는 쓰지 않습니다. 새수강료 폴더가 이미 있으면 저장하지 않습니다.
검토와 저장 사이에 요청이나 파일을 변경하면 다시 검토해야 합니다.

B. 같은 요청을 공통 함수를 쓰는 예제에 적용해 봅니다.

    """+lines[6]+"""

남은반에서도 같은 단가를 쓰기 때문에 E_SHARED_CALL과 남은반을 표시하고
종료 코드 2로 멈추는 것이 정상입니다. 공통 단가를 바꾸면 남은반도 달라집니다.
요청을 등록비 변경으로 바꾸면 정규반에만 쓰는 자리를 따로 검토할 수 있습니다.

C. 실제 저장 원본은 program.omni와 정규 꾸러미(.ons)입니다.
읽기 편의용 unit1.omni와 unit2.omni는 실제 변경 대상이 아닙니다.
옴니스의 계산 코드는 호출계산.omni에, 실행 형태는 callflow.obc에 있습니다.
기존 프로젝트 명령과 실행기, 앞 절의 실습은 그대로 유지합니다.

""").encode()+kit.guide()
def sources():
    items=kit.sources()
    for p in (GUIDE,PDF,SOURCE,IMAGE,OUT/"omnis_callflow.py",OUT/"release"/"omnis_checked_flow.py"):
        items[p.name]=p
    for folder in (SAMPLE,BLOCK):
        for f in folder.iterdir():items[f.relative_to(OUT).as_posix()]=f
    return items
def make():
    for path,extra in ((SAMPLE,""),(BLOCK,SHARED)):
        if not path.exists():make_demo(path,extra=extra)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
def inspect(w):
    assert GUIDE.read_bytes()==guide()
    for folder,extra in ((SAMPLE,""),(BLOCK,SHARED)):
        assert files(folder)==files(make_demo(w/folder.name,extra=extra))
    items=sources()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items)and z.testzip()is None
        assert all(z.read(k)==v.read_bytes()for k,v in items.items())
        home=w/"호출 실습";z.extractall(home)
    cmd="$ErrorActionPreference='Stop'\n"+"\n".join(commands())+"\nif ($LASTEXITCODE -ne 2) {throw 'no refusal'}\nexit 0"
    r=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",cmd],
                     cwd=home,capture_output=True,timeout=90)
    assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr)
    lines=r.stdout.decode().strip().splitlines()
    calc=json.loads("\n".join(lines[:-3]))
    assert calc["calls"]==["참가비","도우미"]and calc["after"]==dict(fixed=9,rate=14,square=0)
    saved=json.loads(lines[-3]);refusal=json.loads(lines[-1])
    assert saved["saved"]and saved["checkedProbes"]==12 and saved["files"]==files(home/"새수강료")
    assert lines[-2]=="[121, 81]"
    assert not refusal["saved"]and refusal["reason"]=="E_SHARED_CALL"and refusal["alsoUsedBy"]==["남은반"]
    assert all(digest(home/k)==digest(p)for k,p in items.items())
    return dict(files=len(items),size=ARCHIVE.stat().st_size,archive=digest(ARCHIVE),
                output=lines[-2],refusal=refusal,preview=saved["copyKey"])
if __name__=="__main__":
    assert __debug__
    make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r)
