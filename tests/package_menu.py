"""Preserve all previous exercises. Re-run them in a clean extraction."""
from trial_menu import OUT,EXE,ROOT,PRIOR,review,files,read,wire,json,Path,patch,digest,checked,save,get,sys,tempfile,shutil
import package_actions as old
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
PAGE=OUT/"OMNIS_조회후편집.html"
ARCHIVE=OUT/"OMNIS_조회후편집_Windows-x64.zip"
COPY=EXE
GUIDE=OUT/"먼저읽기.txt"
prior_guide=old.guide
def steps():
    return ["./omnis.exe run menu.obc 편집순서::다음도구 --arg '[]'",
            """./omnis.exe run menu.obc 편집순서::다음도구 --arg '["원문조회"]'""",
            """./omnis.exe run menu.obc 편집순서::다음도구 --arg '["목록확인"]'""",
            "python -I -X utf8 ./omnis_review.py --demo"]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""17. 조회 후에만 편집을 제안하기    |    OMNIS_조회후편집.html부터 열어 보세요.
표의 왼쪽은 언제나 편집 버튼을 보여 주고, 오른쪽은 목록을 다 읽은 뒤에 보여 줍니다.
각 요청을 클릭하면 두 모델의 답변과 실제 변경 결과까지 비교할 수 있습니다.
화면에는 합성 예제만 들어 있고 네트워크가 필요 없습니다.

A. 옴니스로 쓴 순서 규칙을 실행합니다. 압축을 푼 폴더의 PowerShell 7에서 실행하세요.
"""+block(0,3)+"""

순서대로 처음, 원문만 본 뒤, 목록을 확인한 뒤의 도구입니다. 마지막에만 edit가 나옵니다.
이 명령은 어떤 선택지를 보여 줄지 계산합니다. 파일을 읽거나 바꿀 권한을 주지 않습니다.
편집순서.omni가 규칙이고 menu.obc가 이를 실행하도록 컴파일한 파일입니다.

B. 이미 Python 3.10 이상이 설치돼 있다면 장터 예제로 미리 볼 수 있습니다.
"""+block(3,4)+"""

미리 정한 두 명령으로 마지막 판매 수량 13을 17로 제안합니다. saved는 false입니다.
시작부터 편집기를 검토하는 예입니다. 이 예제에서는 AI를 호출하지 않습니다.
직접 값을 고쳐 새 폴더에 저장할 때는 아래 16절로 이동하세요.

C. 개발자용 실험 연결
omnis_review.py --help에서 옵션을 확인할 수 있습니다. --stdio는 각 차례에 JSON 한 줄을
내보내고 도구 요청 한 줄을 받습니다. --source, --lock, 반복 가능한 --library, --request가
필요합니다. --local-model을 직접 지정하면 같은 PC의 127.0.0.1:11434로 요청과 조회한
목록·사용처 및 요청 시 원문도 전달합니다. 신뢰하는 로컬 서비스와 공개 가능한 자료만 쓰세요.
서비스와 모델은 동봉하지 않습니다. 어댑터는 새 값을 넣는 한 칸 변경만 미리 봅니다.
목록 128개 또는 한 목록의 128칸을 초과해 한 번에 다 읽지 못하면 편집을 열지 않습니다.
사용자가 무엇을 원했는지는 보장할 수 없습니다. 실제 대상과 영향을 직접 확인하세요.
이 어댑터는 원본에 쓰지 않으며 시험에서만 별도 사본의 저장과 실행을 허용했습니다.

""").encode()+prior_guide()
def sources():
    paths=old.sources()
    paths.update({p.name:p for p in (GUIDE,COPY,PAGE,OUT/"omnis_review.py",OUT/"편집순서.omni",OUT/"menu.obc")})
    assert len(paths)==104
    return paths
def inspect(w):
    paths=sources()
    assert GUIDE.read_bytes()==guide()and digest(EXE)==digest(PRIOR/"omnis.exe")
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,sources=lambda:paths):
        r=old.inspect(w)
    root=w/"처음 사용"
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(steps())+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    proc=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True)
    assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:400])
    rows=[json.loads(x)for x in proc.stdout.splitlines()]
    controls=get("controls")
    assert rows==[i["menu"]for i in controls["examples"][:3]]+[controls["stdio"]]
    assert files(root/"장터")==files(OUT/"장터")
    assert all(digest(root/k)==digest(p)for k,p in paths.items())
    return dict(r,menuSteps=len(steps()),demo=rows[-1]["status"])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["menuSteps"])
