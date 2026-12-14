"""Test the exact published bytes on a fresh path, including two more edits."""
from map_successor import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_이어고치기_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_이어고치기_Windows-x64.zip"
DEMO=["실습","사본1","사본2","사본3"]
def lines(i):
    cmd=f'python -X utf8 -B omnis_successor.py {DEMO[i]} $q'
    return [f"$q = '{DEV[i]}'","$r = "+cmd+" --json | ConvertFrom-Json",
            "$r.review.plan.changes | Format-Table alias,function,literalPath,old,new",
            "$r.review.contract.cases | Format-Table entry,args,before,goal",
            cmd+" --expect $r.key --out "+DEMO[i+1]]
def guide():
    text="""옴니스 0.23 개발판 · 저장한 사본을 다시 열고 고치기
Windows x64에서 압축을 풀면 됩니다. 네트워크 연결은 필요 없습니다.

1. OMNIS_이어고치기.html에서 비교 결과를 펼쳐 보세요.
첫 번째 요청을 끝내지 못해 다음 요청을 진행하지 못한 경우도 실패에 포함합니다.
준비 비용을 켜면 프로젝트별 단위표와 이름표 등록 시간과 호출이 더해집니다.

2. 직접 확인하려면 압축을 푼 폴더에서 PowerShell 7.3 이상과 Python 3.11 이상을 사용합니다.
아래 각 묶음을 한 줄씩 실행합니다. 네 번째 줄까지는 검토입니다. 표에서 사용처, 위치와
검사 결과를 확인한 뒤, 원한 변경과 일치할 때만 다섯째 줄로 새 폴더에 저장합니다.
원본이나 기존 폴더를 덮어쓰지 않습니다. 같은 이름의 폴더가 이미 있으면 저장을 중단합니다.

"""
    for i,label in enumerate(("등반의 구간당 이동량을 27m에서 33m로 올립니다.",
                              "사본1에서 방금 고친 같은 자리를 31m로 조정합니다.",
                              "사본2에서 하산의 구간 수와 시간에 모두 비례하는 항목만 고칩니다.")):
        text+=f"2-{i+1}. {label}\n\n"+"\n".join(lines(i))+"\n\n"
    return (text+"""3. 마지막 결과를 옴니스 실행기에서 직접 비교합니다. 아래 단계는 Python이 필요 없습니다.

"""+runline("등반")+"\n"+runline("하산")+"""

구간 수 2, 경과 시간 3에서 등반은 366, 하산은 436입니다. 원본은 둘 다 358입니다.
사본에는 수정한 앱과 정규 꾸러미(.ons), 판본과 단위표, 이름표, 허용 순서, 검산 규칙,
실행 파일이 들어 있습니다. 실습의 unit0.omni와 unit1.omni는 처음 꾸러미를 만든 참고용
원문이라 사본에 복제하지 않습니다. 사본도 다음 요청의 입력으로 쓸 수 있습니다.

이 실습은 두 수량으로 계산하는 예제의 정수 한 자리 변경용입니다. ‘per section 시간당’은
구간 수와 시간의 곱에 비례한다는 뜻입니다. 입력이 모호하면 저장하지 않습니다.
검토값은 파일과 요청이 달라졌는지 확인할 때 쓰며, 작성자의 신원을 증명하지 않습니다.
""").encode()
def runline(role):
    return f"./omnis.exe run 사본3/program.obc 앱::{role}계산 --arg 2 --arg 3"
def files():
    data={f.name:f.read_bytes() for f in (EXE,IMAGE,OUT/"후보판정.obc",TOOLS/"후보판정.omni",TOOLS/"omnis_successor.py",PDF,PAGE,GUIDE)}
    for part in ("choices","quantities","intent","review_intent","alternatives","checked_alternatives"):
        f=TOOLS/("omnis_"+part+".py")
        data[f.name]=f.read_bytes().split(b"\ndef main():")[0]+b"\n"
    # Distribute only the existing pure comparison helper, without all past GUIs.
    helper=(TOOLS/"omnis_rebind.py").read_bytes().split(b"\ndef only_change(",1)[1].split(b"\ndef native_text(",1)[0]
    data["omnis_rebind.py"]=(b"from copy import deepcopy\nfrom omnis_intent import wire\n"
        b"def require(ok,code):\n    if not ok:raise ValueError(code)\n\ndef only_change("+helper)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d)/"demo"
        assert example(folder)["files"]==read(OUT/"checks.json")["chain"]["files"]
        for p in folder.iterdir():data["실습/"+p.name]=p.read_bytes()
    return data
def make():
    GUIDE.write_bytes(guide())
    with ZipFile(ZIP,"w")as z:
        for name,b in sorted(files().items()):
            z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
def inspect(w):
    assert GUIDE.read_bytes()==guide()
    expected=files()
    kit=w/"사본 실습"
    with ZipFile(ZIP)as z:
        assert z.testzip() is None and len(z.namelist())==len(expected)
        assert all(z.read(k)==b for k,b in expected.items())
        z.extractall(kit)
    before=signature(kit/"실습")
    def run(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command","$ErrorActionPreference='Stop'\n"+cmd],
                         cwd=kit,capture_output=True,timeout=95)
        assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode(),p.stdout.decode()[-270:])
        return p.stdout.decode().strip()
    for i in range(3):
        msg=run("\n".join(lines(i)))
        assert "새 사본" in msg and DEMO[i+1] in msg and "앱::등반계산" in msg and "앱::하산계산" in msg
        session=read(kit/DEMO[i+1]/"quantities.json")["session"]
        assert session==read(OUT/"checks.json")["chain"]["sessions"][i]
    values=[int(run(runline(s))) for s in ("등반","하산")]
    assert values==[366,436] and signature(kit/"실습")==before
    return dict(archive=digest(ZIP),entries=len(expected),guide=digest(GUIDE),copies=3,results=values,unchanged=True)
if __name__=="__main__":
    assert __debug__
    if "--build" in sys.argv:make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:result=inspect(Path(d))
    if "--build" in sys.argv:(OUT/"package.json").write_bytes(wire(result).encode())
    assert read(OUT/"package.json")==result
    print(result)
