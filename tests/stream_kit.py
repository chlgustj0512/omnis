"""Create and exercise the actual unpacked Windows user kit."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess,sys
from text16_kit import archive
from stream_edit import EXE,OUT,ROOT,SRC,IMAGE,LINES,digest,save

KIT=OUT/"OMNIS_긴글편집_Windows-x64.zip"
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0구간편집.ps1" -실습
if errorlevel 1 echo PowerShell 7.3 이상과 압축 해제 여부를 확인해 주세요.
pause
"""
GUIDE=r"""옴니스 3-4-4-2 · 긴 글에서 한 구간만 바꾸기

Windows x64에서 새 폴더에 전부 풀어 주세요. 실습용 명령에는 PowerShell 7.3 이상이 필요합니다.
'봄꽃날.cmd'를 열면 옴니스가 예시.txt에서 가운데 한 글자만 바꾸고 사본을 만듭니다.
봄👩🏽‍💻날 → 봄꽃날

내 파일로 시험하기
폴더 안에서 PowerShell을 열고 아래 명령을 한 줄씩 실행합니다.
원본이 UTF-8이어야 합니다. 첫 글자는 1번입니다. 줄바꿈 CRLF도 한 글자입니다.

$작업 = @{파일='.\예시.txt'; 시작=2; 개수=1; 새글='꽃'}
$검토 = .\구간편집.ps1 @작업
$검토
.\구간편집.ps1 @작업 -결과 '.\봄날.txt' -확인 $검토.확인표
.\구간편집.ps1 @작업 -결과 '.\봄날.txt' -확인 $검토.확인표 -대조만

첫 번째 실행은 위치와 파일 지문을 보여 줍니다. 아직 저장하지 않습니다.
두 번째 실행은 새 이름에만 저장하고 다시 대조합니다. 마지막 명령은 이미 만든 사본을 대조합니다.
원본 경로와 내용, 변환 프로그램 혹은 바꿀 값이 달라지면 미리보기부터 다시 합니다.
개수=0이면 해당 위치 앞에 끼워 넣습니다. 새글=''이면 선택 구간을 지웁니다.
파일 첫머리의 U+FEFF도 한 글자로 셉니다. U+0000과 잘못된 UTF-8은 거절합니다.
확인표는 변경 조건을 비교하는 값입니다. 해당 구간이 의도한 구간인지는 직접 확인합니다.
출력 파일은 일반 로컬 드라이브의 새 이름을 사용하세요. 파일의 날짜와 권한 등은 복제하지 않습니다.
저장이 끝난 다음 대조만 실패했다면 경로와 원본이 바뀌지 않았는지 살펴보세요.

옴니스 원문 두 개와 빌드된 프로그램 두 개가 들어 있습니다.
구간편집.omni는 한 구간을 바꾸고 줄표시.omni는 줄 끝의 종류를 순서대로 꺼냅니다.
아래 예시는 파일을 만들지 않습니다.

.\omnis.exe plan-stream .\줄표시.obc 준비 줄표시 완료 --read-file .\구간편집.omni
"""
def kit():
    files=[EXE,IMAGE,LINES,IMAGE.with_suffix(".omni"),LINES.with_suffix(".omni"),
           OUT/"예시.txt",OUT/"구간편집.ps1",OUT/"UNICODE-LICENSE.txt"]
    assert digest(SRC/"구간편집.ps1")==digest(OUT/"구간편집.ps1")
    assert digest(SRC/"줄표시.omni")==digest(OUT/"줄표시.omni")
    members={p.name:p.read_bytes() for p in files}
    members["봄꽃날.cmd"]=CMD.replace("\n","\r\n").encode()
    members["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
    blob=archive(members)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="내 옴니스 ") as tmp:
        d=Path(tmp)
        with ZipFile(BytesIO(blob)) as z:
            assert z.testzip() is None
            z.extractall(d)
        def run(*args,fail=False):
            proc=subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-NoLogo",*args],
                                cwd=d,capture_output=True,timeout=45)
            if fail:assert proc.returncode!=0 and b"E_STREAM_STALE" in proc.stderr,proc.stderr
            else:assert not proc.returncode and not proc.stderr,(proc.stdout,proc.stderr)
            return proc.stdout.decode()
        # Execute the same script invocation as the launcher, without an interactive pause.
        assert "봄꽃날" in run("-File",d/"구간편집.ps1","-실습")
        demo,=d.glob("바꾼글-*.txt")
        assert demo.read_bytes()=="봄꽃날".encode()
        lines=[line for line in GUIDE.splitlines() if line.startswith(("$",".\\"))]
        run("-Command","$ErrorActionPreference='Stop'\n"+"\n".join(lines))
        assert (d/"봄날.txt").read_bytes()==demo.read_bytes()
        for i,v in enumerate(["",'따옴표"와\\기호\r\n\t🌱',"é","-직접"]):
            script=lines[0].replace("꽃",v)+"\n"+lines[1]+"\n"+lines[3].replace("봄날",str(i))
            run("-Command","$ErrorActionPreference='Stop'\n"+script)
            assert (d/f"{i}.txt").read_bytes()==("봄"+v+"날").encode(),i
        run("-Command","\n".join(lines[:2]+["$작업.새글='다름'",lines[3].replace("봄날","거절")]),fail=True)
        assert not (d/"거절.txt").exists() and (d/"예시.txt").read_bytes()=="봄👩🏽‍💻날".encode()
    if "--record" in sys.argv and not KIT.exists():
        with KIT.open("xb") as f:f.write(blob)
    assert KIT.read_bytes()==blob
    return dict(archive=digest(KIT),members=len(members),demo="봄꽃날",guideCommands=len(lines),
                replacements=4,staleRejected=True,launcherScript=True,clicked=False)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=kit()
    save(OUT/"kit.json",result)
    print("PASS",result)
