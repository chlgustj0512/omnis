"""Rebuild the compiler kernels from nothing except the release archive.
Execute every command copied from the Korean getting-started file."""
from test_portable import (ROOT,SOURCE,PRIOR,OUT,EXE,Path,sys,tempfile,read,save,get,execute,checked,
                           digest,sha256,json,os,shutil)
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from fractions import Fraction
from random import Random

ARCHIVE=OUT/"OMNIS_한파일_Windows-x64.zip"
COPY=OUT/"omnis.exe"
READ=ROOT/"src/tools/단일실행안내.txt"

def files():
    items={"omnis.exe":COPY,"먼저읽기.txt":READ,"첫계산.omni":ROOT/"src/tools/첫계산.omni",
          "연락처.omni":ROOT/"examples/values/연락처.omni","게임입력전달.omni":ROOT/"examples/tasks/게임입력전달.omni",
          "UNICODE-LICENSE.txt":SOURCE/"lex/UNICODE-LICENSE.txt"}
    for k in read(PRIOR/"assembly.json")["stage"]["source"]:items["원문/"+k]=SOURCE/k
    return items

def inspect(w):
    assert digest(COPY)==digest(EXE)
    dest=w/"처음 사용";dest.mkdir()
    sources=files()
    with ZipFile(ARCHIVE) as z:
        assert z.testzip() is None and z.namelist()==sorted(sources)
        for name,p in sources.items():
            data=z.read(name);assert p.read_bytes()==data
            f=dest/name;f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(data)
    commands=[s.split()for s in (dest/"먼저읽기.txt").read_text("utf8").splitlines() if s.startswith(".\\omnis.exe ")]
    assert len(commands)==13
    replies=[]
    for n,args in enumerate(commands):
        exe=dest/"omnis.exe"
        assert args[0]==".\\omnis.exe"
        p=checked(exe,*args[1:],cwd=dest)
        text=p.stdout.decode().strip()
        if n in (7,9,10,11):text=json.loads(text)
        replies.append(text)
    assert replies[:7]==["성공(2/3)","성공(7/3)",'실패("인원은 1명 이상이어야 합니다.")',
                         "등록된 연락처 없음","전화번호 확인 권한이 없음","조회 요청 실패",
                         "성공(입력표본(위치: 좌표(가로: -12, 세로: 34), 누름: 모름, 압력: 없음))"],replies[:7]
    assert replies[8]==replies[12]==replies[0] and replies[9]==get("ordinary")["builtins"]
    assert replies[10]==get("renew-positive")["initial"]
    assert (dest/"처음.obc").read_bytes()==(dest/"다시.obc").read_bytes()
    assert all(digest(dest/n)==digest(p) for n,p in sources.items())
    assert all(digest(dest/"새도구"/name)==h for name,h in replies[10]["files"].items())
    # Run the stored, exact arithmetic against an independent oracle.
    rnd=Random(7093)
    pairs=[(0,1),(0,0),(5,-1),(7,3),(10**80+1,7),(-1,3)]
    pairs += [(rnd.randrange(10**24),rnd.randrange(-3,30)) for _ in range(42)]
    for n,m in pairs:
        answer=checked(exe,"run","처음.obc","나누기","--arg",str(n),"--arg",str(m),cwd=dest).stdout.decode().strip()
        expected=f"성공({Fraction(n,m)})" if m>0 else replies[2]
        assert answer==expected,(n,m,answer)
    return dict(binary=digest(COPY),archive=digest(ARCHIVE),size=ARCHIVE.stat().st_size,
                files={n:digest(p) for n,p in sources.items()},replies=replies,numberPairs=len(pairs))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not COPY.exists():shutil.copyfile(EXE,COPY)
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x") as z:
            for name,path in sorted(files().items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),path.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=inspect(Path(folder))
    save("package",result)
    print("PASS",result["size"],len(result["files"]),len(result["replies"]),result["numberPairs"])
