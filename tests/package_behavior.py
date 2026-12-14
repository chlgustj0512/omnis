"""Package the preserved Windows kit and the optional relation-based preview."""
from trial_behavior import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_probes as prior
import subprocess
import shutil

GUIDE=OUT/"먼저읽기.txt"
PAGE=OUT/"OMNIS_변화조건.html"
ARCHIVE=OUT/"OMNIS_변화조건_Windows-x64.zip"
def steps():
    return ["$f = @('run','behavior.obc','변화::일치')",
            "foreach ($x in 8,3,3,2,4) { $f += @('--arg', $x) }",
            """$f += @('--arg','"기본료"','--arg','"이상"','--arg',3,'--arg',6)""",
            "$f += @('--arg','[[8,6,3,2,4],[8,3,6,2,4]]')",
            "./omnis.exe @f"]
def guide():
    return ("""22. 단가와 기본료가 같은 계산에서 기본료만 바꾸기   |   OMNIS_변화조건.html

A. 압축을 푼 폴더에서 PowerShell 7.3 이상으로 실행합니다.
옴니스만 있으면 됩니다. 다섯 수는 경계, 이상 구간의 단가와 고정액,
미만 구간의 단가와 고정액입니다. 원래 식은 8명 이상이면 수 × 3 + 3,
8명 미만이면 수 × 2 + 4입니다. 기본료만 3에서 6으로 올립니다.

    """+"\n    ".join(steps())+"""

[2]가 나옵니다. 첫 후보는 8명일 때 24원이 더 붙습니다.
둘째 후보는 인원에 관계없이 8명부터 딱 3원만 더 붙습니다.
기본료를 단가로 바꿔 다시 실행하면 첫 후보인 [1]이 나옵니다.
일치하는 후보가 없으면 빈 목록 []입니다. 이 명령은 파일을 바꾸지 않습니다.
입력 자료와 선택 조건은 변화조건.omni에 있고 실행 결과는 behavior.obc로 계산합니다.

B. 사용처와 항목을 골라 실제 연결된 예제를 검토하려면 Python 3.11 이상에서
omnis_effects.py를 사용합니다. 모델 없이 JSON 두 줄을 순서대로 전달하는 예입니다.
PowerShell 7에서 실행합니다. 이 요청과 응답은 동봉 예제 전용입니다.

    $a = @('--source','요금/program.omni','--lock','요금/omnis.lock')
    $a += @('--library','요금/unit1.ons','--library','요금/unit2.ons')
    $a += @('--request','예약할 때 8명 이상이면 사람당 가격은 유지하고 기본료 3만 6으로 올려 줘.')
    '{"tool":"list"}','{"tool":"앱::예약계산 | 기본료"}' | python -I -X utf8 ./omnis_effects.py @a --stdio

마지막 응답의 status가 review이고 saved가 false인지 확인합니다.
제안에는 원래 식 위치, 변경값, 영향을 받는 항목과 12개 검사가 들어 있습니다.
8명 예약은 27에서 30, 연습은 27 그대로입니다. 같은 숫자를 가진 다른 사용처와
조건 미만의 동작도 확인합니다. 앱과 가져온 패키지와 잠금 파일은 쓰지 않습니다.

C. 모델 없이 요청만 검토하려면 B에서 만든 $a를 사용하세요.
    python -I -X utf8 ./omnis_request.py @a
interpretation에 사용처, 금액 종류, 구간, 이전 값과 새 값이 표시됩니다.
검산은 판독한 조건을 기준으로 합니다. 원래 의도와 일치하는지 함께 확인하세요.
이 경로도 저장하지 않습니다.

실험용 한국어 판독기는 두 구간의 정수식에만 적용합니다. 수량, 항목, 원래 값,
새 값이나 증감량이 명확해야 합니다. unsupported는 도구가 판정하지 못했다는 뜻입니다.
ask는 모델이 질문을 선택한 경우입니다. 말의 의도는 사람이 최종 확인하세요.
--stdio 대신 --local-model qwen2.5-coder:7b 또는 --local-model llama3.1:8b를 쓰면
설치한 로컬 모델에 요청, 조회 내용, 추가로 요청한 원문을 전달할 수 있습니다.
실험 기록의 omnis_behavior.py는 비교용입니다. 공개 진입점은 omnis_effects.py입니다.

""").encode()+prior.guide()
def sources():
    result=prior.sources()
    result.update({p.name:p for p in (EXE,GUIDE,PAGE,OUT/"behavior.obc",OUT/"변화조건.omni",
                  *(OUT/k for k in ("omnis_request.py","omnis_effects.py","omnis_behavior.py","omnis_review.py",
                                    "omnis_literals.py","omnis_probes.py","omnis_checked.py")))})
    return result
def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)

def direct(root):
    def shell(lines):
        text="$ErrorActionPreference='Stop'\n"+"\n".join(lines)+"\nif ($LASTEXITCODE) {throw 'example failed'}"
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",text],cwd=root,capture_output=True,timeout=45)
        assert not p.stderr and p.returncode==0,(p.stderr,p.stdout[-220:])
        return json.loads(p.stdout.splitlines()[-1])
    assert shell(steps())==[2]
    assert shell([s.replace("기본료","단가")for s in steps()])==[1]
    cli=[s.strip()for s in guide().decode().split("21. 저장 전에")[0].splitlines()if s.startswith("    ")][5:]
    demo=shell(cli[:4])
    direct_preview=shell([*cli[:3],cli[4]])
    assert not direct_preview["saved"]and direct_preview["status"]=="review"
    assert direct_preview["interpretation"]==dict(use="앱::예약계산",field="기본료",band="이상",old=3,new=6)
    assert direct_preview["probes"]==demo["result"]["probes"]
    assert demo["status"]=="review"and not demo["saved"]
    example=demo["result"]
    assert len(example["probes"])==12
    assert all(p["after"]==str(int(p["before"])+(3 if p["entry"]=="앱::예약계산"and int(p["args"][0])>=8 else 0))
               for p in example["probes"])
    src,lock,*libs=paths(root/"요금")
    cmd=[sys.executable,"-I","-X","utf8",root/"omnis_effects.py","--source",src,"--lock",lock,
         "--request",DEMO["request"],"--stdio"]
    for k in libs:cmd+=["--library",k]
    def send(*lines):
        p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=45,input=("\n".join(lines)+"\n").encode())
        assert not p.stderr
        return [json.loads(s)for s in p.stdout.splitlines()]
    query=wire(dict(tool="list"));suggest=wire(dict(tool="앱::예약계산 | 기본료"))
    q=wire(dict(tool="ask",new=42))
    for seq in ([q,query,suggest],[query,q,suggest]):
        events=send(*seq)
        assert events[-1]["status"]=="ask" and not events[-1]["saved"] and len(events)==len(seq)-1+seq.index(q)
    for bad in ('{"tool":"ask","tool":"list"}','{"tool":"앱::예약계산 | 기본료","new":6}',"null"):
        events=send(query,bad,suggest)
        assert events[-1]==dict(status="error",saved=False,reason="E_INPUT")and len(events)==3
    rebuilt=root/"검토본.obc"
    prev.checked(root/"omnis.exe","build",root/"변화조건.omni",rebuilt)
    assert digest(rebuilt)==digest(root/"behavior.obc")
    return example
def inspect(w):
    items=sources()
    with ZipFile(ARCHIVE)as z:
        assert len(z.namelist())==len(items)and z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in items.items())
        root=w/"처음 사용";z.extractall(root)
    demo=direct(root)
    assert all(digest(root/k)==digest(p)for k,p in items.items())
    return dict(example=demo,archive=digest(ARCHIVE),files=len(items),size=ARCHIVE.stat().st_size)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["files"],r["size"])
