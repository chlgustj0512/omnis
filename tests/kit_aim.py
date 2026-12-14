"""Exercise the distributable end to end using only earlier development fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import json, subprocess, sys
from trial_aim import ROOT,OUT,EXE,LIB,RULE,WITNESS,seal,read,digest
from test_aim import SHOP,ROOM
from native_echo import run
from witness_route import SOURCE

KIT=OUT/"OMNIS_목표탐색_Windows-x64.zip"
TOOLS=ROOT/"src/tools"
CMD="""@echo off
chcp 65001 >nul
python -B -X utf8 "%~dp0aim_cli.py"
if errorlevel 1 echo 압축을 모두 풀고 Python 3.11 이상이 설치되어 있는지 확인해 주세요.
pause
"""
GUIDE="""옴니스   /   2-3-1-147   /   실행 결과로 수정안 찾기

Windows x64와 Python 3.11 이상이 필요합니다. 인터넷이나 AI 모델은 사용하지 않습니다.
전체 압축을 새 폴더에 풀고 실습.cmd를 엽니다. 1은 식당, 2는 열람실입니다.
이 실습에서는 사람이 입력할 목표를 미리 준비했습니다. AI의 성적과 구분해 주세요.

식당은 1명과 8명이 왔을 때 모두 테라스 요금이 500원이어야 합니다.
8명에게 4,000원을 받는 안이 제외되는지 확인합니다.
열람실은 두 수정안이 같은 결과를 냅니다. 어떤 문장의 몇 번째 값을 고치는지 비교합니다.
확정한 후보는 새 검토 폴더 안에 reviewed.ons로 저장됩니다. 원본은 그대로 남습니다.
보이지 않은 입력을 모두 검사할 수는 없습니다. 이 예제용 사본을 실제 서비스에 배포하지 마세요.

함께 든 목표.omni와 갈림.omni는 옴니스로 직접 쓴 후보 일치 검사와 입력 구별 함수입니다.
Python은 도구 연결과 대화에 쓰입니다. 추가 Python 패키지 설치는 필요 없습니다.

도구 연결을 시험할 때는 이 폴더에서 python -B -X utf8 aim_cli.py --json 1 을 실행합니다.
첫 줄에 허용된 명령의 형식이 표시됩니다. 아래처럼 한 줄씩 입력해 응답을 확인합니다.
{"tool":"list"}
{"tool":"seek","goals":[{"cases":[4,6],"value":"500"}]}
{"tool":"apply","candidate":1}
공개 예시 번호와 수정 위치 번호는 다릅니다. 새 제안을 시작하면 이전 후보는 무효입니다.
입력은 한 줄에 65,536자까지이며 대화는 최대 다섯 차례입니다.
pins.json은 호스트가 관리하는 실습용 지문 목록입니다. 파일과 목록을 함께 바꾼 공격은 검증하지 않습니다.
"""

def archive(record=False):
    paths=[EXE,LIB,WITNESS,RULE,SOURCE,SHOP,ROOM,SHOP.with_suffix(".examples"),ROOM.with_suffix(".examples"),
           ROOT/"src/trace/식당요금.omni",ROOT/"src/stdlib/evidence/열람실.omni"]
    paths.extend(TOOLS/(name+".py") for name in ("omnis_values","alternative_review","public_review","aim_review","aim_cli"))
    data={p.name:p.read_bytes() for p in paths}
    projects={str(i):dict(app=p.name,revision=read(p)["revision"],examples=p.with_suffix(".examples").name)
              for i,p in enumerate([SHOP,ROOM],1)}
    pins=dict(files={p.name:digest(p) for p in paths},projects=projects)
    data["pins.json"]=json.dumps(pins,ensure_ascii=False,sort_keys=True).encode()
    data["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
    data["실습.cmd"]=CMD.replace("\n","\r\n").encode()
    if record and not KIT.exists():
        with ZipFile(KIT,"x",compression=ZIP_DEFLATED) as z:
            for name,b in sorted(data.items()):z.writestr(ZipInfo(name),b,compress_type=ZIP_DEFLATED)
    with ZipFile(KIT) as z:
        assert sorted(data)==sorted(z.namelist()) and z.testzip() is None
        assert all(z.read(k)==b for k,b in data.items())
    return data

def check(record):
    data=archive(record)
    proofs=read(OUT/"precheck.json")["copies"]
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="목표 실습 ") as tmp:
        home=Path(tmp)
        with ZipFile(KIT) as z:z.extractall(home)
        def call(s,*args,code=0):
            p=subprocess.run([sys.executable,"-B","-X","utf8",home/"aim_cli.py",*args],
                input=s.encode(),cwd=home,capture_output=True,timeout=90)
            assert p.returncode==code,(p.returncode,p.stderr.decode(),p.stdout.decode()[-260:])
            if code:
                assert '사본 확인 완료' not in p.stdout.decode() and '검사한 안' not in p.stdout.decode()
                return p.stderr.decode().strip()
            assert not p.stderr
            return p.stdout.decode()
        def copies():return {p for p in home.glob("검토-*/reviewed.ons")}
        for i in (1,2):
            existing=copies()
            out=call(f"{i}\n{i}\n")
            dest,=copies()-existing
            assert "사본 확인 완료" in out and digest(dest)==proofs[i-1]["copy"]
            assert run("run",dest,*(["테라스요금","--arg","8"] if i==1 else ["창가자리","--arg","참"]),
                exe=home/"omnis.exe").decode().strip()==("500" if i==1 else "예약")
        def session(*actions):
            s="\n".join(actions)+"\n"
            return [json.loads(r) for r in call(s,"--json","1").splitlines()]
        listing='{"tool":"list"}'
        asked=session('{"tool":"list","tool":"source"}','{"tool":"ask","question":"어느 좌석인가요?"}')
        assert asked[1]==dict(error="E_TOOL") and asked[-1]["status"]=="ask" and len(copies())==2
        assert session(*[listing]*5)[-1]==dict(status="limit") and len(copies())==2
        sent=session(listing,'{"tool":"seek","goals":[{"cases":[4,6],"value":"500"}]}',
                            '{"tool":"apply","candidate":1}')
        assert sent[-1]["status"]=="copy" and sent[-1]["result"]["proof"]==proofs[0]["copy"] and len(copies())==3
        assert all((home/k).read_bytes()==v for k,v in data.items())
        file=home/SHOP.with_suffix(".examples").name
        file.write_bytes(file.read_bytes()+b" ")
        assert call("1\n1\n",code=2)=="E_EVIDENCE_FILE" and len(copies())==3
    return dict(archive=digest(KIT),members=len(data),copies=3,ask=1,limit=1,tampered="E_EVIDENCE_FILE")

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    recording="--record" in sys.argv
    doc=check(recording)
    f=OUT/"kit.json"
    if recording:seal(f,doc)
    assert read(f)==doc
    print(doc)
