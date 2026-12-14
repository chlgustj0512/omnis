"""Walk through the exact offline archive. Model calls are never used for this check."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from unittest.mock import patch
import sys,subprocess,json
import package_scalar as prior
from revision_lookup import OUT,ROOT,EXE,DEMO,cli,read,seal,digest

KIT=OUT/"OMNIS_판본빌드_Windows-x64.zip"
SCRIPT=ROOT/"src/values/판본확인.ps1"
NOTE="""옴니스 139   /   같은 판본에서 같은 실행 파일 만들기

압축을 모두 푼 뒤 판본확인.cmd를 실행하세요. Windows x64와 PowerShell 7.3 이상을 사용합니다.
같은 정규 패키지를 이름만 바꿔 복사합니다. 두 이름으로 만든 실행 파일을 대조하고 결과를 보여 줍니다.
원본은 유지하고 새로 만든 폴더에 복사본과 실행 파일 두 개를 둡니다.
대조에 성공했다는 말은 이 도구가 해당 판본에서 같은 실행 파일을 만들었다는 뜻입니다.
사용자가 원한 수정과 정확히 맞는지는 동작과 변경 위치를 따로 검사해야 합니다.
AI 실험은 별도로 진행했습니다. 이 실행판에서 모델을 호출하거나 자료를 외부로 보내지 않습니다.
기본 build 명령은 기존과 같이 원래 이름을 기록합니다. 이번 경로는 단독 정규 패키지에서 사용합니다.

기존 값 편집 예제도 들어 있습니다. 한칸바꾸기.cmd에서 만든 사본은 일반 build를 사용합니다.
"""
def files():
    with patch.object(prior,"EXE",EXE):
        data=prior.files()
    data[SCRIPT.name]=SCRIPT.read_bytes()
    data["판본확인.cmd"]=data["한칸바꾸기.cmd"].replace(prior.SCRIPT.name.encode(),SCRIPT.name.encode())
    data["먼저읽기.txt"]=(NOTE+"\n"+prior.NOTE).encode("utf-8-sig")
    del data["검사표.json"]
    data["검사표.json"]=json.dumps({k:sha256(d).hexdigest() for k,d in data.items()},ensure_ascii=False,indent=2).encode()
    return data

def check(record=False):
    data=files()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="두 이름 ") as tmp:
        folder=Path(tmp)
        file=folder/"archive.zip"
        with ZipFile(file,"x") as z:
            for k,b in sorted(data.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        home=folder/"판본 도구"
        with ZipFile(file) as z:
            assert z.testzip() is None
            z.extractall(home)
        def invoke(name,*args):
            r=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",home/name,*args],
                            capture_output=True,cwd=home,timeout=50)
            assert not r.returncode and not r.stderr,(r.stdout.decode(),r.stderr.decode()[:800])
            return r.stdout.decode()
        assert "검토만 마쳤습니다." in invoke(prior.SCRIPT.name,"-미리보기")
        before=set(home.iterdir())
        result=invoke(SCRIPT.name)
        work,=set(home.iterdir())-before
        a,b=sorted(work.glob("*.obc"))
        copied,=work.glob("*.ons")
        assert digest(copied)==digest(DEMO)
        assert a.read_bytes()==b.read_bytes() and digest(a)==read(OUT/"revision.json")["stable"]["imageSha256"]
        assert digest(a) in result and '바이트 단위로 일치' in result
        assert '[["대기", "대기"], ["대기", "대기"]]' in result and '[거짓, 거짓]' in result
        assert all((home/k).read_bytes()==b for k,b in data.items())
        if record and not KIT.exists():
            with KIT.open("xb") as stream:stream.write(file.read_bytes())
        assert KIT.read_bytes()==file.read_bytes()
        return dict(sha256=digest(file),image=digest(a),preview=True,modelCalls=0,unchanged=True,
                    launcherTest="pwsh -File",files=len(data))
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    result=check(record)
    target=OUT/"kit.json"
    if record and not target.exists():seal(target,result)
    assert read(target)==result
    print(result)
