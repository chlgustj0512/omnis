"""Add a checked ONS1 sample and a review workflow to the complete prior guide."""
from test_list_edit import ROOT,OUT,EXE,SOURCE,PRIOR,sys,Path,shutil,tempfile,patch,json,save,get,checked,digest,read
import package_signatures as old
from list_history import with_fixture
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_한칸수정_Windows-x64.zip"
PAGE=OUT/"OMNIS_한칸수정.html"
FIX=OUT/"소량.ons"
def ids():
    doc=read(FIX)
    item,=[n["id"]for n in doc["nodes"]if n["kind"]=="return"]
    return doc["revision"],item
def steps():
    rev,uid=ids()
    lines=[f"$base = '{rev}'",f"$item = '{uid}'",
       "./omnis.exe go 소량.ons 소량",
       "$plan = ./omnis.exe preview-item 소량.ons $base $item 13 808 --at 3 | ConvertFrom-Json",
       "$plan | Format-List",
       "./omnis.exe replace-item 소량.ons $base 수정.ons $item 13 808 --at 3 --expect $plan.revision",
       "./omnis.exe go 수정.ons 소량"]
    return [s.replace("./omnis.exe", '& "./omnis.exe"')for s in lines]
previous_guide=old.guide
def guide():
    return ("""14. 처음 보는 분은 여기서 시작하세요   |   목록 한 칸 수정
OMNIS_한칸수정.html은 인터넷 없이 열리는 안내서입니다. 이 폴더의 PowerShell에서 아래 순서로 실습할 수 있습니다.
동봉한 소량.ons의 세 번째 칸만 13에서 808로 바꿉니다. 원본은 그대로 남습니다.

A. 먼저 이 다섯 줄로 검토하세요.
"""+'\n'.join('    '+s for s in steps()[:5])+"""

원본은 [13, 814, 13]입니다. position이 3, old가 13, new가 808인지 확인하세요.
revision은 검사를 마친 새 판본의 지문입니다. 여기까지는 파일이 생기지 않습니다.
판본 지문은 파일 내용의 일치 여부만 확인합니다. 명령을 보낸 사람의 권한을 증명하지 않습니다.

B. 확인한 숫자가 뜻과 맞을 때에만 같은 창에서 다음 두 줄을 실행하세요.
"""+'\n'.join('    '+s for s in steps()[5:])+"""

수정.ons가 새로 생기고 [13, 814, 808]이 나옵니다. 같은 경로에는 두 번 저장할 수 없습니다.
--at 3을 빼고 미리 보면 13이 두 곳이라 E_MULTIPLE로 멈춥니다. --at 2는 원래 814라 E_PRIOR로 멈춥니다.
수정.ons를 다시 편집할 때에는 새 기준 판본을 사용하세요. --expect는 A에서 검토한 결과를 B와 대조합니다.
자유로운 문장만 보고 자동으로 수정하지 마세요. 아래 1~13절은 기존 예제와 검사 안내입니다.

""").encode()+previous_guide()
def files():
    sources=old.files()
    sources.update({p.name:p for p in (COPY,GUIDE,PAGE,FIX,OUT/"literal.obc",OUT/old.ADAPTER.name)})
    for k in get("renew-positive")["source"]:sources["원문/"+k]=SOURCE/k
    assert len(sources)==91
    return sources
def inspect(w):
    sources=files()
    assert GUIDE.read_bytes()==guide() and digest(COPY)==digest(EXE)
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,get=with_fixture,files=lambda:sources):
        r=old.inspect(w)
    root=w/"처음 사용";tool=root/"omnis.exe"
    orig=root/FIX.name;out=root/"수정.ons"
    assert digest(orig)==digest(FIX) and not out.exists()
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(steps())+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    proc=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True)
    assert proc.returncode==0 and not proc.stderr and out.exists(),(proc.stdout,proc.stderr)
    rev,uid=ids()
    plan=json.loads(checked(tool,"preview-item",orig,rev,uid,"13","808","--at","3").stdout)
    for n,code in [([],"E_MULTIPLE"),(["--at","2"],"E_PRIOR")]:
        checked(tool,"preview-item",orig,rev,uid,"13","808",*n,fail=code)
    assert digest(orig)==digest(FIX) and read(out)["revision"]==plan["revision"]
    assert json.loads(checked(tool,"go",out,"소량").stdout)==[13,814,808]
    assert all(x in proc.stdout for x in (b"[13, 814, 13]",b"[13, 814, 808]",plan["revision"].encode()))
    return dict(r,plan=plan,edited=digest(out))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["plan"])
