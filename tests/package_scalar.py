"""Ship the exact measured host. Test the Windows walkthrough from an extracted archive."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import sys,subprocess,json
from test_scalar import OUT,ROOT,EXE,DEMO,cli

KIT=OUT/"OMNIS_값편집_Windows-x64.zip"
SCRIPT=ROOT/"src/values/값편집.ps1"
NOTE="""옴니스 138   /   같은 ‘대기’ 네 칸 중 한 칸만 바꾸기

압축을 모두 풀고 한칸바꾸기.cmd를 실행하세요. Windows x64와 PowerShell 7.3 이상이 필요합니다.
처음에는 첫화면의 두 번째 칸을 ‘준비’로 바꾸는 검토안이 나옵니다.
1을 누르고 Enter를 입력하면 연습 폴더가 생깁니다. 다른 입력은 취소합니다.
새로 만든 원문(.omni), 정규 패키지(.ons), 실행 파일(.obc)에서 결과를 각각 검사합니다.
다른 화면과 알림 두 칸은 바뀌지 않아야 합니다. 원래 파일은 그대로 둡니다.

다른 선택은 이 폴더에서 PowerShell로 실행할 수 있습니다.
./값편집.ps1 -미리보기
./값편집.ps1 -화면 두번째화면 -칸 1 -표시 완료
./omnis.exe run ./표시와알림.ons
./omnis.exe run ./표시와알림.ons 알림

정규 패키지에서 문장의 고정 ID를 찾아 사용합니다. 원문 번호는 달라질 수 있습니다.
예제 화면에서만 입력을 준비, 시작, 완료로 한정합니다. 명령 자체는 글자·정수·판정을 지원합니다.
검토 확인값은 편집할 위치와 값의 일치를 확인합니다. 사용자의 의도를 자동으로 판단하지 않습니다.
이 연습에는 인터넷, 모델, Python이 필요 없습니다. AI 실험용 모델과 개인 코드는 들어 있지 않습니다.
"""
CMD='''@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0값편집.ps1"
if errorlevel 1 echo 실행에 실패했습니다. PowerShell 7.3 이상과 안내문을 확인하세요.
pause
'''
def files():
    data={p.name:p.read_bytes() for p in [EXE,DEMO,SCRIPT,ROOT/"examples/edit/표시와알림.omni"]}
    data["한칸바꾸기.cmd"]=CMD.replace("\n","\r\n").encode()
    data["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    data["검사표.json"]=json.dumps({k:sha256(d).hexdigest() for k,d in data.items()},ensure_ascii=False,indent=2).encode()
    return data

def check(record=False):
    data=files()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="값 편집 ") as tmp:
        folder=Path(tmp)
        file=folder/"archive.zip"
        with ZipFile(file,"x") as z:
            for k,b in sorted(data.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        home=folder/"연습 도구"
        with ZipFile(file) as z:
            assert z.testzip() is None
            z.extractall(home)
        def invoke(answer,*args):
            r=subprocess.run(["pwsh","-NoProfile","-File",home/SCRIPT.name,*args],input=answer.encode(),
                             capture_output=True,cwd=home,timeout=50)
            assert not r.returncode and not r.stderr,(r.stdout.decode(),r.stderr.decode()[:800])
            return r.stdout.decode()
        assert "검토만 마쳤습니다." in invoke("","-미리보기")
        assert "취소했습니다." in invoke("0\n")
        assert len(list(home.iterdir()))==len(data)
        cases=[]
        for pane,slot,label in [("첫화면",2,"준비"),("두번째화면",1,"완료"),("두번째화면",2,"시작"),("첫화면",1,"시작")]:
            prior=set(home.iterdir())
            result=invoke("1\n","-화면",pane,"-칸",str(slot),"-표시",label)
            assert "검증 통과" in result
            child,=set(home.iterdir())-prior
            assert len(list(child.iterdir()))==3
            expected=[["대기","대기"],["대기","대기"]]
            expected[int(pane=="두번째화면")][slot-1]=label
            for p in child.iterdir():
                assert json.loads(cli("run",p,exe=home/"omnis.exe"))==expected
            cases.append(expected)
        assert all((home/k).read_bytes()==b for k,b in data.items())
        if record and not KIT.exists():KIT.write_bytes(file.read_bytes())
        assert KIT.read_bytes()==file.read_bytes()
        return dict(sha256=sha256(file.read_bytes()).hexdigest(),observed=cases,preview=True,cancel=True,
                    modelCalls=0,unchanged=True)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    result=check(record)
    target=OUT/"kit.json"
    if record and not target.exists():target.write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")
    assert json.loads(target.read_bytes())==result
    print(result)
