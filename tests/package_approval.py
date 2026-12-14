"""No model, network, Python, access to the original projects or permission to edit them."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
from hashlib import sha256
import sys,json,subprocess
from trial_approval import ROOT,OUT,read,seal,digest,BIN
from cost_approval import MODULES,CSV,IMAGE,PACKAGE,NAMES,ARMS,cmd
from page_approval import VIEW

SCRIPT=ROOT/"src/tools/편집실측.ps1"
KIT=OUT/"OMNIS_편집실측_Windows-x64.zip"
GUIDE=r"""옴니스 131 · 정확한 변경과 실패를 포함한 비용

압축을 전부 풀고 OMNIS_정확한변경.html을 여세요.
인터넷이나 설치된 AI 모델이 없어도 결과를 읽을 수 있습니다.

1. 위치를 스스로 찾은 과제의 정확한 완료 수를 먼저 보세요.
2. ‘실패 비용과 전체 시도’를 펼치면 실패까지 합한 비용을 볼 수 있습니다.
3. 아래의 요청을 골라 어떤 후보를 보고 무엇을 바꿨는지 확인하세요.
4. ‘보류 요청 보기’로 같은 변경을 아직 하면 안 되는 요청과 비교하세요.
5. 위치가 지정된 경우와 보류해야 하는 경우는 변경 성공 수에서 따로 뺐습니다.

직접 다시 계산하려면 Windows x64와 PowerShell 7.5에서 이 폴더를 여세요.

.\편집실측.ps1
.\편집실측.ps1 -집단 지정
.\편집실측.ps1 -집단 질문

표의 한 줄은 한 시도입니다. ‘시도’는 요청 번호와 회차의 난수 시작값을 연결한 표시입니다.
과제표.json은 실험 전에 고정한 요청과 회차에서 만들었습니다.
시도기록.csv의 판정과 수치는 실행 직후 기록에서 뽑았습니다. 원본은 그대로 보관하세요.
검사표.json은 파일 내용이 달라졌는지 확인합니다. 배포자의 신원을 증명하는 서명은 아닙니다.
PowerShell은 파일 대조와 표시만 맡습니다. 분모 검사, 합산과 나눗셈은 옴니스에서 합니다.
1초는 1,000,000마이크로초입니다. 7/2는 7 나누기 2 즉 3.5입니다.
통과 수가 0이면 통과당 값은 산출 불가입니다. 실패 비용은 남습니다.
토큰은 모델이 처리한 글 조각 수입니다. 금액은 확인할 수 없습니다.

계산 원문은 원문 폴더에 있고 고정 식별자가 붙은 묶음은 편집실측.ons입니다.
.\omnis.exe build .\편집실측.ons .\다시계산.obc
Get-FileHash .\편집실측.obc, .\다시계산.obc

두 값이 같으면 이 실행기로 계산 코드를 다시 번역한 결과가 같은 것입니다.
이 도구는 저장된 기록에서 비용을 검산합니다. 모델 호출이나 사용자 코드 수정은 하지 않습니다.
"""

def encode(data): return (json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode()

def artifacts(home,native):
    d={p.name:p.read_bytes() for p in (BIN,SCRIPT)}
    for file in (CSV,IMAGE,PACKAGE):
        d[file.name]=(home/file.name).read_bytes()
    d.update({"원문/"+p.name:p.read_bytes() for p in MODULES})
    d["과제표.json"]=encode({label:native["plans"][key] for key,label in NAMES.items()})
    d["검사표.json"]=encode({k:sha256(d[k]).hexdigest() for k in [BIN.name,IMAGE.name,CSV.name,"과제표.json"]})
    d["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
    return d

def exercise(home,native):
    executable=home/BIN.name
    dest=home/"다시계산.obc"
    cmd(executable,"build",home/PACKAGE.name,dest)
    assert digest(dest)==native["files"][IMAGE.name]
    def call(*args,bad=False):
        reply=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",home/SCRIPT.name,*args],
                             cwd=home,timeout=90,capture_output=True)
        assert bool(reply.returncode)==bad,reply.stderr.decode()[-650:]
        if bad:
            assert b"E_EVIDENCE" in reply.stderr and not reply.stdout
            return
        assert not reply.stderr
        return reply.stdout.decode()
    summary=call()
    checks=0
    for key,label in NAMES.items():
        doc=json.loads(call("-집단",label,"-원문출력"))
        assert len(doc)==len(ARMS)
        for row,(arm,title) in zip(doc,ARMS.items(),strict=True):
            v=native["groups"][key][arm]
            assert row["방식"]==title and row["집단"]==label
            assert all(row[k]==v[k] for k in ("시도수","통과수","오저장"))
            for k in ("건당입력","건당출력","건당도구","건당초"):
                assert row[k]==(v[k] or "산출 불가")
            assert row["전체시간"]==v["전체비용"]["마이크로초"]
            assert row["실패시간"]==v["실패비용"]["마이크로초"]
            if key=="open": assert row["건당초"] in summary
            checks+=1
    file=home/CSV.name
    file.write_bytes(file.read_bytes()+b"\r\n")
    call(bad=True)
    return checks

def check(record=False):
    native=read(OUT/"native.json")
    files=artifacts(OUT,native)
    files[VIEW.name]=VIEW.read_bytes()
    if record and not KIT.exists():
        with ZipFile(KIT,"x") as z:
            for k,v in sorted(files.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="비용 재현 ") as tmp:
        d=Path(tmp)
        with ZipFile(KIT) as z:
            assert sorted(z.namelist())==sorted(files) and z.testzip() is None
            assert all(z.read(k)==v for k,v in files.items())
            z.extractall(d)
        checks=exercise(d,native)
        return dict(archive=digest(KIT),groups=checks,members=len(files),tampering="E_EVIDENCE",
                    binary=digest(BIN),script=digest(SCRIPT),view=digest(VIEW),modelCalls=0)

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv: seal(OUT/"kit.json",data)
    assert read(OUT/"kit.json")==data
    print(data)
