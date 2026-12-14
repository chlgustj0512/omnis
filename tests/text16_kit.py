"""Offline end-user package for Unicode 16, including a working import and locked examples."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import subprocess,sys,io
from text16_vectors import ROOT,SRC,EXE,OUT,LIB,IMAGE,cli,save,digest,read
KIT=OUT/"OMNIS_한글자_Windows-x64.zip"
README="""옴니스 문자 라이브러리 · Unicode 16.0.0
Windows x64에서 압축을 모두 푸세요.

1. 문자확인.cmd를 열면 한글 자모, 국기, 가족 이모지, 악센트가 들어 있는 예시가 실행됩니다.
   대화형 예제에는 PowerShell 7.3 이상이 필요합니다. 콘솔 글꼴에 따라 묶음이 다르게 보일 수 있습니다.
2. 폴더 안에서 PowerShell을 열고 직접 입력할 수도 있습니다.

.\\문자확인.ps1 -원문 '봄👩🏽‍💻날' -시작 2 -개수 1 -새글 '꽃'
.\\문자확인.ps1 -파일 .\\이름표.omni -결과 .\\글자수.json

두 번째 명령은 UTF-8 파일을 집계해 새 JSON 파일을 만듭니다. 기존 결과는 덮어쓰지 않습니다.
파일 첫머리의 U+FEFF도 원문에 포함하며 U+0000은 현재 실행기의 제한으로 거절합니다.

3. 아래 실행에는 PowerShell 스크립트나 AI가 필요하지 않습니다.

.\\omnis.exe run .\\이름표.obc
.\\omnis.exe run .\\nameplate.obc

4. 직접 작성한 프로그램에 연결할 때는 이름표.omni 또는 nameplate.omni를 참고하세요.

.\\omnis.exe build .\\이름표.omni .\\새이름표.obc --lock .\\문자.lock --library .\\문자.ons
.\\omnis.exe run .\\새이름표.obc

한글 별명은 문자.lock, 영어 별명은 graphemes.lock을 사용합니다. 고정문자.omni는 문자.ons의 ID를 포함한 원문입니다.
공개 함수는 길이(length), 부호수(scalars), 경계(offsets), 나누기(split), 조회(at), 자르기(slice), 교체(replace)입니다.
길이와 구간은 글자 묶음 단위입니다. 화면 너비와 다릅니다. 시작은 1부터, 경계의 바이트 위치는 0부터입니다.
성공(없음)은 구간이 존재하지 않는 경우, 성공(있음(""))은 빈 구간입니다.
사용한 Unicode 데이터의 권리 고지는 UNICODE-LICENSE.txt에 있습니다.
"""
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0문자확인.ps1"
if errorlevel 1 echo PowerShell 7.3 이상과 압축 해제 여부를 확인해 주세요.
pause
"""

def archive(files):
    buf=io.BytesIO()
    with ZipFile(buf,"w") as z:
        for rel,blob in sorted(files.items()):
            z.writestr(ZipInfo(rel,(2026,12,14,0,0,0)),blob,compress_type=ZIP_DEFLATED)
    return buf.getvalue()

def kit():
    inputs=[EXE,IMAGE,LIB,SRC/"문자확인.ps1",SRC/"이름표.omni",SRC/"nameplate.omni",SRC/"UNICODE-LICENSE.txt",
        OUT/"문자파일.obc",OUT/"문자.lock",OUT/"graphemes.lock",OUT/"이름표.obc",OUT/"nameplate.obc",OUT/"고정문자.omni"]
    files={x.name:x.read_bytes() for x in inputs}
    files["먼저읽기.txt"]=README.replace("\n","\r\n").encode("utf-8-sig")
    files["문자확인.cmd"]=CMD.replace("\n","\r\n").encode()
    blob=archive(files)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="글자 확인 ") as tmp:
        d=Path(tmp)
        with ZipFile(io.BytesIO(blob)) as z:
            assert z.testzip() is None
            z.extractall(d)
        exe=d/"omnis.exe"
        for name,alias in [("이름표","문자"),("nameplate","graphemes")]:
            img=d/(name+" 재빌드.obc")
            cli("build",d/(name+".omni"),img,"--lock",d/(alias+".lock"),"--library",d/"문자.ons",exe=exe)
            assert img.read_bytes()==(d/(name+".obc")).read_bytes()
            assert cli("run",img,exe=exe)=='성공("한👨‍👩‍👧‍👦🇰🇷…")'
        def ps(*args,error=False):
            r=subprocess.run(["pwsh","-NoLogo","-NoProfile","-NonInteractive","-File",d/"문자확인.ps1",*args],
                cwd=d,capture_output=True,timeout=40)
            if error:assert r.returncode!=0
            else:assert not r.returncode and not r.stderr,r.stderr.decode()[:600]
            return r.stdout.decode()
        base=ps()
        assert "글자 4개 · 부호 14개 · 45바이트" in base and "0 · 9 · 17 · 42 · 45" in base
        assert '성공(있음("봄꽃날"))' in ps("-원문","봄👩🏽‍💻날","-시작","2","-개수","1","-새글","꽃")
        assert '성공(있음(""))' in ps("-원문","","-시작","1","-개수","0")
        assert "성공(없음)" in ps("-원문","꿈","-시작","0")
        assert "글자 4개" in ps("-원문",'a"\\\r\n')
        f=d/"긴 파일.txt";out=d/"글자수.json"
        f.write_bytes(("한"*10000).encode())
        assert '글자 10000개' in ps("-파일",f,"-결과",out)
        assert read(out)=={"bytes":90000,"scalars":30000,"graphemes":10000}
        old=digest(out)
        ps("-파일",f,"-결과",out,error=True)
        assert digest(out)==old
        assert all((d/k).read_bytes()==data for k,data in files.items())
    if not KIT.exists() and "--record" in sys.argv:
        with KIT.open("xb") as f:f.write(blob)
    assert KIT.read_bytes()==blob
    return dict(files=len(files),sha256=digest(KIT),examples=2,powershell=7,offline=True)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=kit()
    save(OUT/"kit.json",result)
    print(result)
