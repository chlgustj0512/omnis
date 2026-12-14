"""Keep prior exercises and verify the new use-site review from a clean extraction."""
from trial_targets import *
import package_menu as old
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess

PAGE=OUT/"OMNIS_대상선택.html"
ARCHIVE=OUT/"OMNIS_대상선택_Windows-x64.zip"
COPY=EXE
GUIDE=OUT/"먼저읽기.txt"
previous_guide=old.guide
def steps():
    return ["$app = @{ Source='장터/주문.omni'; Lock='장터/omnis.lock' }",
            "$app.Library = @('장터/창고.ons','장터/연습.ons')",
            "./Review-OmnisUse.ps1 @app -UsedBy 화면::주함수",
            "./Review-OmnisUse.ps1 @app -UsedBy 화면::주함수 -Keep 화면::표시용",
            "$q = ./Review-OmnisUse.ps1 @app -UsedBy 화면::표시용 | ConvertFrom-Json",
            "$q | ConvertTo-Json -Compress",
            "$pick = @{ UsedBy='화면::표시용'; Session=$q.session; Proposed='판매::수량' }",
            "./Review-OmnisUse.ps1 @app @pick -Preview -Old '13' -New '17' -At '3'",
            "python -I -X utf8 ./omnis_targets.py --demo"]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""18. 함수를 쓰는 곳으로 후보를 찾기   |   OMNIS_대상선택.html에서 실험 결과를 볼 수 있습니다.
먼저 압축을 푼 폴더에서 PowerShell 7.3 이상으로 실행합니다. A~C에는 모델이나 Python이
필요 없습니다. 조직의 실행 정책이 스크립트를 허용할 때 사용할 수 있는 실습입니다.

A. 값을 사용하는 곳이 화면의 주함수라면 어느 목록이 후보일까요?
"""+block(0,3)+"""

4곳입니다. many는 아직 대상을 하나로 좁히지 못했다는 뜻입니다.

B. 표시용 기능을 보호하면서 주함수에 영향을 주는 후보를 봅니다.
"""+block(3,4)+"""

표시용에서 쓰는 판매::수량이 제외되어 세 곳만 남습니다.
이번에는 표시용이 바뀌어야 한다고 정합니다.
"""+block(4,6)+"""

unique이고 판매::수량 한 곳만 남았는지 확인하세요. none이면 조건에 맞는 곳이 없습니다.

C. 요청한 기능과 선택한 대상이 일치하면 마지막 13을 17로 바꾸는 계획을 만듭니다.
"""+block(6,8)+"""

saved는 false입니다. 이 명령에는 저장 기능이 없습니다. 잘못된 판본, 모호한 결과,
알 수 없는 보호 대상, 다른 제안은 거절합니다. 실제로 호출될지와 원하는 동작까지는
확인하지 않습니다. 필수 사용처와 보호 대상은 직접 지정합니다. 조건의 정확성을
확인하세요. 여러 필수 조건은 모두 만족해야 합니다. 이름은 모듈::함수로 구분합니다.
연결한 프로젝트 전체의 사용처 이름이 Windows 명령 길이를 넘으면 처리를 멈춥니다.

D. 선택 실습. Python 3.10 이상이면 실제 이름을 선택지로 제공하는 실험용 연결 도구로
미리 정한 두 명령을 재생할 수 있습니다. 이 명령은 모델을 호출하지 않습니다.
"""+block(8,9)+"""

아래 17절의 --stdio 또는 --local-model 연결에도 별도 파일 omnis_targets.py를 쓸 수 있습니다.
이 모드에서는 처음부터 편집이 보입니다. 실제 목록을 다 읽은 뒤에만 target에 그 목록의
이름을 제공합니다. 모호한 대상을 저절로 선택하지 않습니다. 모델이 유효한 다른 곳을
고를 수도 있습니다. A~C의 사람이 지정한 범위 조건은 AI에게 자동으로 전달되지 않습니다.

""").encode()+previous_guide()
def sources():
    paths=old.sources()
    paths.update({p.name:p for p in (GUIDE,COPY,PAGE,OUT/"omnis_review.py",OUT/"omnis_targets.py",
        OUT/"Review-OmnisItems.ps1",OUT/"Review-OmnisUse.ps1",OUT/"사용처범위.omni",OUT/"scope.obc")})
    assert len(paths)==109
    return paths
def inspect(w):
    paths=sources()
    assert GUIDE.read_bytes()==guide()and digest(EXE)==digest(PRIOR/"omnis.exe")
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,sources=lambda:paths):
        r=old.inspect(w)
    root=w/"처음 사용"
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(steps())+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True,timeout=90)
    assert not p.returncode and not p.stderr,(p.stderr,p.stdout[:240])
    rows=[json.loads(x)for x in p.stdout.splitlines()]
    scope=get("scope");contract=scope["contract"]
    assert rows==[contract[k]for k in ("all","protected","unique","preview")]+[scope["selector"]["demo"]]
    assert files(root/"장터")==files(OUT/"장터")
    assert all(digest(root/k)==digest(p)for k,p in paths.items())
    return dict(r,consumerSteps=len(steps()),matched=rows[2]["candidates"],saved=rows[3]["saved"])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["consumerSteps"])
