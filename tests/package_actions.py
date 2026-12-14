"""Check all inherited guide examples inside the unpacked release, plus the new chapter."""
from item_actions import *
import package_project_items as old
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
PAGE=OUT/"OMNIS_증감수정.html"
ARCHIVE=OUT/"OMNIS_증감수정_Windows-x64.zip"
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
prior_guide=old.guide
def steps():
    return [*old.steps()[:2],"$v = ./omnis.exe items @link --context 1 4 | ConvertFrom-Json",
        "$v.rows | Format-Table site,alias,function,values",
        "$v.rows[2].consumers | Format-Table module,name",
        "$edit = @('--session',$v.session,'--add','3','13','4','--at','3')",
        "$p = ./omnis.exe preview-items @link @edit | ConvertFrom-Json",
        "$p.changes | Format-Table alias,function,position,old,delta,new",
        "./omnis.exe save-items @link @edit --expect $p.ticket --out 증가본",
        "./omnis.exe run 증가본/program.obc 화면::주함수"]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""16. 새 값과 늘릴 양을 구별하기   |   먼저 펼쳐 볼 것은 OMNIS_증감수정.html입니다.
AI가 어떤 값을 골랐고 실제로 어느 목록이 바뀌었는지 인터넷 없이 볼 수 있습니다.
아래 실습은 동봉한 장터 예제 전용입니다. 압축을 푼 폴더의 PowerShell에서 실행하세요.
첫 실습에는 모델, Python, 별도 설치가 필요하지 않습니다.

A. 연결된 목록과 판매 수량을 사용하는 함수를 조회합니다.
"""+block(0,5)+"""

목록 번호는 1부터 시작합니다. PowerShell에서 $v.rows[2]는 세 번째 행입니다.
3번이 판매 수량 [13, 814, 13]이고 표시용과 주함수에서 쓰이는지 확인하세요.

B. 판매의 마지막 수량을 4 늘립니다. 여기까지는 저장하지 않습니다.
"""+block(5,8)+"""

old는 13, delta는 4, new는 17입니다. --add 자리에 --set을 쓰면 결과는 4입니다.
줄이려면 양 대신 음수를 씁니다. 검토했던 연산을 바꾸면 새로 검토해야 합니다.

C. 대상과 결과가 모두 맞을 때에만 새 폴더에 저장하고 실행하세요.
"""+block(8,10)+"""

결과는 [[13, 814, 17], [13, 814, 13], ...]으로 시작합니다. 원래 폴더는 유지됩니다.
목록별 moreValues가 참이면 128칸 뒤가 더 있습니다. --read로 나머지를 조회하세요.
moreSites가 참이면 같은 조회의 --session 지문과 --context 다음첫번호 개수를 함께 씁니다.
사용처는 실행할 가능성이 있는 연결입니다. 실제 실행 여부까지 보장하지 않습니다.
15절은 두 곳을 새 값으로 지정하는 기존 실습입니다.

""").encode()+prior_guide()
def sources():
    archive=old.files()
    archive.update({p.name:p for p in (GUIDE,COPY,PAGE,OUT/"Review-OmnisItems.ps1")})
    assert len(archive)==100
    return archive
def inspect(w):
    paths=sources()
    assert GUIDE.read_bytes()==guide()and digest(COPY)==digest(EXE)
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,files=lambda:paths):
        r=old.inspect(w)
    root=w/"처음 사용"
    src=files(root/"장터")
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(steps())+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    proc=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True)
    assert not proc.returncode and not proc.stderr and b"[[13, 814, 17], [13, 814, 13]" in proc.stdout,(proc.stderr,proc.stdout[:400])
    assert files(root/"장터")==src==files(DEMO)
    image=root/"증가본/program.obc"
    values=call(BEFORE,"run",image,"화면::주함수")
    assert values[:2]==[[13,814,17],[13,814,13]]
    assert all(digest(root/k)==digest(p)for k,p in paths.items())
    return dict(r,actionSteps=len(steps()),increase=digest(image))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    copy()
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["actionSteps"])
