"""Reproduce the recorded greenhouse example using the offline archive alone."""
from map_spans import *
from check_spans import MODULE,OBC
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_원문위치_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_원문위치_Windows-x64.zip"
DEMO=other.BASE/"2"
Q=read(other.SUITE)["cases"][2]["steps"][0]["request"]
def guide():
    return f"""옴니스 0.23 개발판 · 같은 숫자 여섯 곳 중 한 곳만 고치기

압축을 풀고 OMNIS_원문위치.html을 열면 두 시험의 요청, 실제 모델 응답과 비용을 볼 수 있습니다.
두 쪽 요약은 PDF에 있습니다. 둘 다 인터넷 없이 열 수 있습니다.

1. 같은 구절을 찾는 실습
Windows x64용입니다. 압축을 푼 폴더에서 PowerShell 7.3 이상을 열고 실행합니다.

./omnis.exe spans --text '가가가가' --find '가가' --limit 2
./omnis.exe spans 실습/unit0.ons --within 1-4 --find 557

첫 결과는 겹치는 0, 3번 위치와 다음 위치 6을 보여 줍니다. 위치 단위는 UTF-8 바이트입니다.
두 번째는 펼친 꾸러미의 1-4 문장 안에서 찾습니다. 문장 바깥은 문맥에 포함되지 않습니다.
원문구간.omni는 내장 구간 기능의 옴니스 소스입니다.

2. 실제 사본 만들기
이 부분에는 Python 3.11 이상이 필요합니다. 실험에 쓰인 모델은 포함하지 않습니다.
모델 없이 구간 확인과 기존 편집 검사를 실행합니다. 원본은 바꾸지 않습니다.

$q = '{Q}'
$r = python -X utf8 -B omnis_anchors.py 실습 $q --json | ConvertFrom-Json
$r.evidence.request.results | Format-Table text,byteRange
$r.evidence.source.results | Format-Table left,text,right
$r.review.plan.changes | Format-Table alias,position,old,new

위 결과에서 은하 쪽 여섯 번째 557을 530으로 고치는지 검토합니다. 다음 명령은 아직 없는
새 폴더 ‘사본’에만 저장합니다. 다음 검토를 할 때는 새 폴더명을 사용합니다.

python -X utf8 -B omnis_anchors.py 실습 $q --expect $r.proof.key --out 사본
./omnis.exe run-many 사본/program.obc --case 앱::온실예상 --arg 3 --arg 6 --case 앱::노지예상 --arg 3 --arg 6

온실은 16079, 노지는 16160입니다. 묘목 3개에 27씩 줄어 전체는 81 줄었습니다.
실습은 등록된 정수 한 곳을 고치는 예입니다. 승인값은 대조용 지문이며 접근 권한을 발급하지 않습니다.
""".encode()
def files():
    prior=before.OUT/"OMNIS_원문대조_Windows-x64.zip"
    assert digest(prior)==read(PREV)["archive"]
    with ZipFile(prior) as z:
        result={k:z.read(k) for k in z.namelist() if k.endswith(".py") and "/" not in k}
    for f in (EXE,IMAGE,READER,before.OUT/"후보판정.obc",MODULE,OBC,TOOLS/"omnis_anchors.py",PDF,PAGE,GUIDE):
        result[f.name]=f.read_bytes()
    for f in DEMO.iterdir():
        if f.is_file():result["실습/"+f.name]=f.read_bytes()
    return result
def pack():
    GUIDE.write_bytes(guide())
    with ZipFile(ZIP,"w") as z:
        for name,b in sorted(files().items()):
            z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
def inspect(w):
    assert GUIDE.read_bytes()==guide()
    contents=files()
    kit=w/"실습 폴더"
    with ZipFile(ZIP)as z:
        assert z.testzip() is None and len(z.namelist())==len(contents)
        assert all(z.read(k)==b for k,b in contents.items())
        z.extractall(kit)
    before_files=signature(kit/"실습")
    def execute(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",
            "$ErrorActionPreference='Stop'\n"+cmd],cwd=kit,capture_output=True,timeout=120)
        assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode(),p.stdout.decode()[-360:])
        return p.stdout.decode().strip()
    commands=[s for s in guide().decode().splitlines() if s.startswith(("./","$","python "))]
    assert json.loads(execute(commands[0]))["next"]["byte"]==6
    assert len(json.loads(execute(commands[1]))["results"])==6
    msg=execute("\n".join(commands[2:-1]))
    assert "저장한 사본" in msg and "【557】" in msg and "앱::온실예상" in msg
    result=[r["value"]for r in json.loads(execute(commands[-1]))["results"]]
    assert result==["16079","16160"] and before_files==signature(kit/"실습")
    record,=[r for r in before.lines(other.LOG) if r["project"]==2 and r["saved"]]
    assert signature(kit/"사본")==record["files"]
    return dict(archive=digest(ZIP),entries=len(contents),guide=digest(GUIDE),outputs=result,
                unchanged=True,compiler=digest(kit/"omnis.exe"))
if __name__=="__main__":
    assert __debug__
    if "--build" in sys.argv:pack()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=inspect(Path(d))
    driver.sealed(OUT/"package.json",result);print(result)
