"""Verify previous guide steps and the linked edit workflow against the released binary."""
from test_project_items import ROOT,OUT,EXE,SOURCE,PRIOR,sys,Path,shutil,tempfile,patch,json,save,get,checked,digest,read
from project_market import DEMO,ENTRY,VALUES,expected
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_list_edit as old
import subprocess
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_연결수정_Windows-x64.zip"
PAGE=OUT/"OMNIS_연결수정.html"
SCRIPT=OUT/"Review-OmnisItems.ps1"
previous_guide=old.guide
def steps():
    return ["$link = @('장터/주문.omni','--lock','장터/omnis.lock')",
        "$link += @('--library','장터/창고.ons','--library','장터/연습.ons')",
        "$v = ./omnis.exe items @link | ConvertFrom-Json",
        "$v.rows | Format-Table site,alias,function,length",
        "$edit = @('--session',$v.session,'--set','3','13','808','--at','3')",
        "$edit += @('--set','1','814','99')",
        "$p = ./omnis.exe preview-items @link @edit | ConvertFrom-Json",
        "$p.changes | Format-Table alias,function,position,old,new",
        "./omnis.exe save-items @link @edit --expect $p.ticket --out 수정본",
        "./omnis.exe run 수정본/program.obc 화면::주함수"]
def guide():
    lines=steps()
    def group(a,b):return "\n".join("    "+x for x in lines[a:b])
    return ("""15. 연결된 두 목록을 함께 고치기   |   장터 예제
OMNIS_연결수정.html에서 실제 AI 편집 실험과 오답을 볼 수 있습니다.
아래 실습은 사람이 두 대상을 직접 정합니다. AI나 인터넷을 쓰지 않습니다.
이 폴더의 PowerShell에서 진행하세요. 장터 폴더의 원본은 유지합니다.

A. 두 꾸러미에서 같은 이름의 목록을 찾습니다.
"""+group(0,4)+"""

3번이 판매의 수량, 1번이 연습의 수량일 때만 계속하세요.
이 번호는 지금 조회한 프로젝트에만 적용됩니다. 다른 프로젝트에 재사용하지 마세요.

B. 판매 수량의 세 번째 13은 808로, 연습 수량의 유일한 814는 99로 바꿀 계획을 확인합니다.
"""+group(4,8)+"""

C. 별명과 위치, 변경 전후 숫자가 모두 뜻과 같을 때만 아래 두 줄을 실행하세요.
"""+group(8,10)+"""

결과는 [[13, 814, 808], [13, 99, 13], ...]으로 시작합니다. 새 폴더에만 저장합니다.
같은 이름의 폴더가 있으면 멈춥니다. 변경 전후 지문은 내용의 일치를 검증합니다.
검토만 하려면 B에서 멈추세요. 선택 도구 Review-OmnisItems.ps1도 조회와 미리보기만 합니다.
아래는 기존 실습입니다.

""").encode()+previous_guide()
def files():
    sources=old.files()
    sources.update({p.name:p for p in (COPY,GUIDE,PAGE,SCRIPT,OUT/"literal.obc",OUT/"Find-OmnisLiteral.ps1",OUT/"소량.ons")})
    for k in get("renew-positive")["source"]:sources["원문/"+k]=SOURCE/k
    for p in DEMO.iterdir():sources["장터/"+p.name]=p
    assert len(sources)==99
    return sources
def getfixture(k):
    if k=="frozen":return read(ROOT/"output/signature-0.23/frozen.json")
    return get(k)
def inspect(w):
    sources=files()
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,with_fixture=getfixture,files=lambda:sources):
        r=old.inspect(w)
    root=w/"처음 사용";tool=root/"omnis.exe"
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(steps())+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    proc=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True)
    assert proc.returncode==0 and not proc.stderr and b"[[13, 814, 808], [13, 99, 13]"in proc.stdout,(proc.stderr,proc.stdout[:320])
    output=root/"수정본";img=output/"program.obc"
    wanted=dict(VALUES);wanted.update({"판매::수량":[13,814,808],"연습::수량":[13,99,13]})
    assert json.loads(checked(tool,"run",img,ENTRY).stdout)==expected(wanted)
    assert all(digest(root/k)==digest(p)for k,p in sources.items())and len(list(output.iterdir()))==5
    return dict(r,linkedSteps=len(steps()),linked=digest(img))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["linkedSteps"])
