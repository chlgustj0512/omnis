"""Package the public examples and replay each change with an independent expectation."""
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import json,sys,subprocess
from text16_kit import archive
from native_side import ROOT,OUT,EXE,SOURCE,MODULE,read,digest,seal,cli,equal_report

SRC=SOURCE.parent
DEMO=ROOT/"output/roles-0.23/전시요금.ons"
CASES=DEMO.with_suffix(".examples")
SCRIPT=SRC/"기능대조.ps1"
KIT=OUT/"OMNIS_기능별비교_Windows-x64.zip"
VIEW=OUT/"OMNIS_기능별비교.html"
TEMPLATE=ROOT/"tests/side_demo.html"
SAMPLES=OUT/"samples.json"
APP=SRC/"가게별합계.omni"
LIB=OUT/"모으기.ons"
LOCK=OUT/"모으기.lock"
DEMOAPP=OUT/"가게별합계.obc"
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0기능대조.ps1"
if errorlevel 1 echo PowerShell 7.3 이상과 압축 해제 여부를 확인해 주세요.
pause
"""
NOTE=r"""옴니스 144 · 기능별 입력과 수정 전후 비교

1. 압축을 전부 풀고 OMNIS_기능별비교.html을 열어 보세요.
세 사본은 모두 한 기능만 바뀌었습니다. 어떤 사본이 0명일 때도 요금을 받는지 비교해 보세요.
열기 버튼으로 group-examples가 만든 대조표도 확인할 수 있습니다. 파일은 외부로 보내지 않습니다.
임의로 연 파일은 표시만 합니다. 검증은 원본과 사본을 옴니스 실행기로 직접 비교해야 합니다.

2. Windows x64와 PowerShell 7.3 이상에서 기능대조.cmd를 실행하면 사본을 직접 만듭니다.
원본은 그대로 유지합니다. 실행 폴더 아래에 새 폴더를 하나 만들고 사본과 대조표를 저장합니다.
다음 명령은 조건이 틀린 사본만 시험합니다.

.\기능대조.ps1 -실습 빈자리

3. 같은 이름을 묶는 옴니스 함수를 다른 프로그램에서도 이용할 수 있습니다.
아래 첫 명령은 가게별 금액 합계를 계산합니다. 두 번째는 처음 나타난 가게 순서대로 행 번호를 보여 줍니다.
세 번째는 이 라이브러리를 불러오는 원문에서 실행할 프로그램을 새로 만듭니다.

.\omnis.exe run .\가게별합계.obc
.\omnis.exe run .\모으기.obc 모으기::위치 --arg '["꽃집","서점","꽃집","서점","꽃집"]'
.\omnis.exe build .\가게별합계.omni .\내합계.obc --lock .\모으기.lock --library .\모으기.ons

재실행 시 내합계.obc가 이미 있으면 다른 새 이름을 사용하세요.
실행기의 하위 명령과 도움말은 .\omnis.exe --help로 볼 수 있습니다.
옴니스 실행에는 Python과 외부 모델이 필요하지 않습니다.
"""
def exercise(d,mode="전체"):
    p=subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-File",d/SCRIPT.name,"-실습",mode],
                     cwd=d,capture_output=True,timeout=70)
    assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode()[:470])
    dirs=sorted(d.glob("전시대조-*"),key=lambda x:x.stat().st_ctime_ns)
    work=dirs[-1]
    samples={}
    for name,want in {"상설":4,"빈자리":1,"기획":0}.items():
        if mode not in ("전체",name):continue
        copy=work/(name+".ons")
        grouped=read(work/(name+".json"))
        args=[d/DEMO.name,read(DEMO)["revision"],copy,read(copy)["revision"],d/CASES.name,digest(CASES),
              "--changed-entries","1"]
        original=json.loads(cli("compare-examples",*args,exe=d/EXE.name))
        equal_report(original,grouped)
        assert grouped["scopePassed"] and grouped["changedEntries"]==1
        assert [g["cases"] for g in grouped["groups"]]==[[1,3,5],[2,4,6]]
        main=cli("run",copy,exe=d/EXE.name)
        assert main==("[500, 0]" if name=="상설" else "[0, 500]")
        misses=[]
        targets=[]
        for i,r in enumerate(grouped["results"]):
            assert r["args"]==[str([0,1,8][i//2])]
            assert r["entry"]==["상설전시요금","기획전시요금"][i%2]
            expected="500" if i in (3,5) else "0"
            targets.append(expected)
            assert r["after"]==cli("run",copy,r["entry"],"--arg",*r["args"],exe=d/EXE.name)
            if r["after"]!=expected:misses.append(i+1)
        assert len(misses)==want
        if name=="빈자리":assert misses==[2]
        samples[name]=dict(main=main,report=grouped,targets=targets,misses=misses)
    assert len(list(work.iterdir()))==len(samples)*2
    assert all(digest(d/p.name)==digest(p) for p in (DEMO,CASES,SCRIPT))
    return samples
def render():
    payload=json.dumps(read(SAMPLES),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*SAMPLES*/null")==1
    return template.replace("/*SAMPLES*/null",payload).encode()
def library(d):
    generated=d/"모으기.lock"
    cli("lock",generated,LIB,"모으기","모으기")
    assert generated.read_bytes()==LOCK.read_bytes()
    image=d/"가게별합계.obc"
    cli("build",APP,image,"--lock",generated,"--library",LIB)
    assert digest(image)==digest(DEMOAPP)
    for keys,values,want in [
            ([],[],"성공([])"),(["한","한","한"],[8,5,-3],"성공([5, 5])"),
            (["가"],[],'실패("E_LENGTH")'),(["하나","하나"],[10**90,1],f"성공([{10**90+1}])")]:
        assert cli("run",image,"정산::계산","--arg",json.dumps(keys,ensure_ascii=False),
                   "--arg",json.dumps(values))==want
    return read(LIB)["revision"]

def check(record=False,samples_only=False):
    files={p.name:p.read_bytes() for p in (EXE,DEMO,CASES,SCRIPT,MODULE,SOURCE,APP,LIB,LOCK,DEMOAPP)}
    files["기능대조.cmd"]=CMD.replace("\n","\r\n").encode()
    files["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="옴니스 기능별 ") as tmp:
        w=Path(tmp)
        if not samples_only:
            assert VIEW.read_bytes()==render()
            files[VIEW.name]=VIEW.read_bytes()
        blob=archive(files)
        with ZipFile(BytesIO(blob)) as z:
            assert z.testzip() is None
            z.extractall(w)
        demo=exercise(w)
        if record and not SAMPLES.exists():seal(SAMPLES,demo)
        assert demo==read(SAMPLES)
        if samples_only:return list(demo)
        assert exercise(w,"빈자리")=={"빈자리":demo["빈자리"]}
        probe=w/"개발"
        probe.mkdir()
        revision=library(probe)
        commands=[s for s in NOTE.splitlines() if s.startswith(".\\omnis.exe ")]
        r=subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-Command","\n".join(commands)],
                         cwd=w,capture_output=True,timeout=50)
        assert not r.returncode and not r.stderr,(r.returncode,r.stderr.decode()[:400])
        assert "성공([9000, 17000])" in r.stdout.decode() and "성공([[1, 3, 5], [2, 4]])" in r.stdout.decode()
        assert digest(w/"내합계.obc")==digest(DEMOAPP)
        original=(w/CASES.name).read_bytes()
        (w/CASES.name).write_bytes(original+b"\n")
        refused=subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-File",w/SCRIPT.name],
                     cwd=w,capture_output=True,timeout=40)
        assert refused.returncode and "입력 예시가 바뀌었습니다" in refused.stderr.decode()
        assert len(list(w.glob("전시대조-*")))==2
        if record and not KIT.exists():
            with KIT.open("xb") as file:file.write(blob)
        assert KIT.read_bytes()==blob
    return dict(archive=digest(KIT),files=len(files),demoMismatches=[len(x["misses"]) for x in demo.values()],
                guideCommands=len(commands),libraryRevision=revision,staleInputsRejected=True,launcherScript=True)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--samples" in sys.argv:print(check(True,True))
    else:
        data=check("--record" in sys.argv)
        if "--record" in sys.argv and not (OUT/"kit.json").exists():seal(OUT/"kit.json",data)
        assert read(OUT/"kit.json")==data
        print(data)
