"""Exercise the release in a clean folder, keeping every prior example available."""
from trial_clarify import *
import package_targets as old
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess

PAGE=OUT/"OMNIS_변경확인.html"
ARCHIVE=OUT/"OMNIS_변경확인_Windows-x64.zip"
COPY=EXE
GUIDE=OUT/"먼저읽기.txt"
previous_guide=old.guide
def steps():
    demo="python -I -X utf8 ./omnis_question.py --demo"
    return [demo]+["'"+answer+"' | "+demo+" --interactive"for answer in ("1","3","")]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""19. 같은 값이 두 곳에 있을 때   |   OMNIS_변경확인.html을 열면 비교 결과를 볼 수 있습니다.
장터 예제의 판매 수량은 13, 814, 13입니다. “판매 수량 13을 17로 바꿔 줘.”라고 하면
몇 번째 칸을 바꿀까요? 고정된 두 명령으로 목록 조회와 편집 제안을 재생합니다.
AI 서비스와 인터넷은 필요 없습니다. 이 절의 명령에는 Python 3.10 이상이 필요합니다.
압축을 푼 폴더에서 PowerShell 7.3 이상으로 한 줄씩 실행합니다.

A. 1번을 제안했지만 요청에는 순번이 없습니다. choices에 1과 3이 있는지 보세요.
"""+block(0,1)+"""

B. 사용자가 직접 1번 또는 3번을 선택할 때의 미리보기입니다. 마지막 줄은 취소합니다.
"""+block(1,4)+"""

각 줄은 별도의 실행입니다. position이 각각 1, 3인지, 취소 시 cancelled인지 확인하세요.
모두 saved가 false입니다. 직접 답하려면 첫 번째 명령 끝에 --interactive를 붙이세요.
칸 번호는 1부터 셉니다. 빈 줄로 취소합니다. 값이 빠졌다면 현재 값과 최종 값을
공백으로 구분해 적습니다. 예를 들어 13을 -11로 바꾸려면 13 -11로 답합니다.

C. 개발용 연결
아래 17절의 실행 옵션과 제한이 적용됩니다. 파일명은 omnis_question.py입니다.
--stdio에서는 질문이 나오면 종료합니다. 같은 입력을 모델과 사람이 함께 쓸 수 없습니다.
--local-model과 --interactive를 함께 주면 사람이 터미널에서 직접 답할 수 있습니다.
프로젝트가 바뀌거나 답이 유효하지 않으면 새로 시작하세요. 이 도구는 정수 한 칸에
한해 일부 표현만 인식합니다. 단어가 겹치거나 문장이 복잡하면 잘못 해석할 수 있습니다.
검토 결과는 저장 허가가 아닙니다. 대상과 변경 전후 값을 사람이 확인해야 합니다.

""").encode()+previous_guide()
def sources():
    paths=old.sources()
    paths.update({p.name:p for p in (GUIDE,COPY,PAGE,OUT/"omnis_review.py",OUT/"omnis_clarify.py",OUT/"omnis_question.py",
        OUT/"변경확인.omni",OUT/"답변계획.omni",OUT/"답변포함.omni",OUT/"intent.obc",OUT/"answer.obc")})
    assert len(paths)==117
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
    rows=[json.loads(x)for x in p.stdout.splitlines()if x.startswith(b"{")]
    cli=get("controls")["cli"]
    assert rows==[cli["question"],*cli["options"]]and not any(x["saved"]for x in rows)
    assert files(root/"장터")==files(OUT/"장터")
    assert all(digest(root/k)==digest(p)for k,p in paths.items())
    return dict(r,questionSteps=len(steps()),choices=rows[0]["choices"],saved=False)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["questionSteps"])
