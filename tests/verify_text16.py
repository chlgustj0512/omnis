"""Bind the actual conformance data, package, executable, tests, kit and reports."""
import sys,subprocess,re
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
from text16_vectors import ROOT,SRC,EXE,IMAGE,OUT,LIB,PARENT,read,digest,save,ucd
from text16_kit import archive,KIT
from text16_view import VIEW
PROOF=OUT/"verification.json"
ZIP=OUT/"OMNIS_문자재검증.zip"
DOC=ROOT/"docs/implementation/TEXT16.md"
PLAN=DOC.with_name("TEXT16-PLAN.md")
OLD=PARENT/"verification.json"
INTRO="""옴니스 · 문자 3-4-4-1 검증
Windows x64, PowerShell 7.3 이상, Python 3.14.4에서 확인했습니다.
모두 압축을 푼 폴더의 PowerShell에서 아래 명령을 실행합니다.
python -B -X utf8 .\\tests\\text16_check.py

이 검사는 인터넷과 AI 없이 동작합니다. 배포한 실행기와 라이브러리의 파일 지문을 대조하고
공식 사례와 추가 입력, 한글과 영어, 판본 불일치, 조각 끝, 잘못된 부호를 시험합니다.
작업 폴더 안 tmp에 검사용 임시 파일을 만듭니다. 화면은 브라우저를 띄우지 않고 데이터와 파일을 재검사합니다.
화면 조작 시험은 원래의 별도 검사 결과입니다. 하위 output/text16-0.23 폴더에 실습판과 화면이 있습니다.
src/stdlib/text16에 옴니스 원문·사용 고지와 표 생성기, tests/data/text16에 입력 기준이 있습니다.
기존 Windows 옴니스 실행 파일을 포함합니다. 실행기를 원문부터 재제작하는 자료는 별도 배포됩니다.
"""
def check(deep):
    assert digest(OLD)=="963e3934a2c7abf11ffcfb95b7d02294e7e43416ee362443db33325a742c691a"
    parent=read(OLD)
    assert digest(EXE)==parent["compiler"]
    for k,h in parent["files"].items():assert digest(ROOT/k)==h,k
    files=[p for f in [SRC,ucd.DATA] for p in f.iterdir() if p.is_file()]
    files.extend([*(ROOT/"tests").glob("text16_*.py"),ROOT/"tests/text16_view.html",EXE])
    files.extend(p for p in OUT.iterdir() if p.is_file() and p not in (ZIP,PROOF))
    rel=lambda p:p.relative_to(ROOT).as_posix()
    kit={rel(p):p.read_bytes() for p in files}
    kit["검증안내.txt"]=INTRO.encode("utf-8-sig")
    blob=archive(kit)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="재검증 묶음 ") as tmp:
        d=Path(tmp)
        with ZipFile(BytesIO(blob)) as z:
            assert z.testzip() is None
            z.extractall(d)
        for p in files:assert digest(d/rel(p))==digest(p)
        if deep:
            subprocess.run([sys.executable,"-B","-X","utf8",d/"tests/text16_check.py"],cwd=d,check=True,timeout=300)
    for p in (DOC,PLAN):
        for url in re.findall(r"\]\(([^)]*)\)",p.read_text("utf8")):
            if url.startswith("https://"):continue
            target=(p.parent/url).resolve()
            assert target.is_file() or target in [ZIP,PROOF],target
    if "--record" in sys.argv and not ZIP.exists():
        with ZIP.open("xb") as f:f.write(blob)
    assert ZIP.read_bytes()==blob
    files.extend((Path(__file__),DOC,PLAN,ZIP))
    assert read(OUT/"vectors.json")["image"]==digest(IMAGE)
    assert read(OUT/"regression.json")["rebuild"]["revision"]==read(LIB)["revision"]
    assert read(OUT/"stream.json")["image"]==digest(OUT/"문자파일.obc")
    assert read(OUT/"screen.json")["sha256"]==digest(VIEW)
    assert read(OUT/"kit.json")["sha256"]==digest(KIT)
    return dict(format="omnis-text16/1",previous=digest(OLD),previousFiles=len(parent["files"]),
        engine=digest(EXE),ucd="16.0.0",sourceArchive="c86dd81f2b14a43b0cc064aa5f89aa7241386801e35c59c7984e579832634eb2",
        verificationKit=digest(ZIP),files={rel(p):digest(p) for p in files})
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check("--deep" in sys.argv or "--record" in sys.argv)
    save(PROOF,result)
    print("PASS",len(result["files"]),digest(PROOF))
