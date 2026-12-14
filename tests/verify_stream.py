"""Bind the stream compiler to the two immutable predecessors, source and independent kits."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
from zipfile import ZipFile
from tempfile import TemporaryDirectory
import subprocess,sys,json,re
from text16_vectors import ROOT,SRC,OUT as TEXT,PARENT,digest,read,save,ucd
from text16_kit import archive
from stream_edit import EXE,OUT,IMAGE,LINES,SRC as STREAM
from stream_kit import KIT

PROOF=OUT/"verification.json"
ZIP=OUT/"OMNIS_긴글재검증.zip"
DOC=ROOT/"docs/implementation/STREAM-EDIT.md"
PREVIOUS={TEXT:"e678dc7ea9d14e62a36940aa0e613299ba30562d9a4017ca17475dc49fd8987d",
          PARENT:"963e3934a2c7abf11ffcfb95b7d02294e7e43416ee362443db33325a742c691a"}
INTRO=r"""옴니스 · 3-4-4-2 긴 글 편집 재검증

Windows x64에서 폴더 전체를 풀어 PowerShell 7.3 이상에서 아래 명령을 실행합니다.
Python 3.14에서 확인했습니다. 외부 라이브러리, 인터넷, AI가 필요 없습니다.

python -B -X utf8 .\tests\stream_recheck.py

포함한 실행기와 프로그램을 사용합니다. 원문에서 새로 빌드하는 절차는 별도 원문 빌드 묶음에 있습니다.
임시 폴더에서 125개 사본을 실제로 만들고 1,093개 공식 자료에 대해 구간 하나씩의 미리보기를 대조합니다.
오류 거절과 동시에 같은 이름을 쓰는 작업, 다시 압축을 푼 실습판의 결과도 확인합니다.
재검증 범위는 edits, guards, kit 세 가지입니다. 이전 버전 회귀와 AI 비용 검산은 원래 작업 공간에서 진행했습니다.
"""

def rel(path):return path.relative_to(ROOT).as_posix()

def kit(deep):
    files=[ROOT/"tests"/k for k in ("stream_edit.py","stream_guards.py","stream_recheck.py","stream_kit.py",
                                    "text16_kit.py","text16_vectors.py")]
    files.extend([SRC/"make_tables.py",SRC/"UNICODE-LICENSE.txt",ROOT/"examples/tasks/화면닫기.omni"])
    files.extend(p for p in ucd.DATA.glob("*.txt.gz"))
    files.extend(p for p in STREAM.iterdir() if p.is_file())
    files.extend([EXE,IMAGE,LINES,KIT,*[OUT/k for k in
        ("예시.txt","구간편집.ps1","구간편집.omni","줄표시.omni","UNICODE-LICENSE.txt","edits.json","guards.json","kit.json")]])
    members={rel(p):p.read_bytes() for p in files}
    members["검증안내.txt"]=INTRO.encode("utf-8-sig")
    members["files.json"]=json.dumps({k:sha256(v).hexdigest() for k,v in members.items()},sort_keys=True).encode()
    blob=archive(members)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="재검증 ") as tmp:
        d=Path(tmp)
        with ZipFile(BytesIO(blob)) as z:
            assert z.testzip() is None
            z.extractall(d)
        for p in files:assert digest(d/rel(p))==digest(p)
        if deep:
            subprocess.run([sys.executable,"-B","-X","utf8",d/"tests/stream_recheck.py"],
                           cwd=d,check=True,timeout=480)
    if "--record" in sys.argv and not ZIP.exists():
        with ZIP.open("xb") as f:f.write(blob)
    assert ZIP.read_bytes()==blob
    return files

def verify():
    import clean_stream
    files=kit("--deep" in sys.argv)
    previous={}
    for directory,sha in PREVIOUS.items():
        path=directory/"verification.json"
        assert digest(path)==sha
        entries=read(path)["files"]
        for key,value in entries.items():assert digest(ROOT/key)==value,key
        previous[rel(path)]=len(entries)
        files.append(path)
    source=clean_stream.archive()
    built=read(OUT/"clean.json")
    assert built["archive"]==source["archive"] and built["compiler"]==digest(EXE)
    assert built["emptyCache"] and not built["usedPrepared"] and not built["priorExecutableCount"]
    assert built["generations"]==built["builtPrograms"]==2
    meta=read(OUT/"rebuild.json")
    assert meta["compiler"]==[digest(EXE).upper()]*2
    assert meta["stream"]==digest(STREAM/"transform.inc").upper()
    assert (OUT/"구간편집.omni").read_bytes()==(TEXT/"문자파일.omni").read_bytes()+b"\n"+(STREAM/"글자편집.omni").read_bytes()
    for key in ("edits","guards","regression","recount","kit"):
        assert read(OUT/(key+".json"))
    assert read(OUT/"kit.json")["archive"]==digest(KIT)
    assert read(OUT/"recount.json")["originalScores"]==digest(PARENT/"scores.json")
    assert read(OUT/"recount.json")["recountHost"]==read(OUT/"regression.json")["executable"]==digest(EXE)
    for link in re.findall(r"\]\(([^)]+)\)",DOC.read_text("utf8")):
        if link.startswith("https://"):continue
        p=(DOC.parent/link).resolve()
        assert p.is_file() or p==PROOF,p
    files.extend(p for p in OUT.iterdir() if p.is_file() and p!=PROOF)
    files.extend(ROOT/"tests"/n for n in ("stream_regression.py","stream_ai_compat.py","clean_stream.py",
                                         "clean_diagnostics.py","clean_pages.py","verify_stream.py"))
    files.extend((DOC,ROOT/"build-stream.ps1",ROOT/"build-diagnostics.ps1"))
    return dict(format="omnis-stream-verification/1",previousFiles=previous,compiler=digest(EXE),
                tests=read(OUT/"edits.json")["completeCopies"],failedWrites=read(OUT/"guards.json")["failedSavesWithoutFiles"],
                files={rel(p):digest(p) for p in sorted(set(files))})
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--kit" in sys.argv:
        print("PASS kit",len(kit(True)))
    else:
        doc=verify()
        save(PROOF,doc)
        print("PASS",doc["previousFiles"],len(doc["files"]),doc["compiler"])
