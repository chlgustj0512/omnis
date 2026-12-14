"""Two read-only paths. Native amount/substring tools and optional local interactive preview."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import json,sys,subprocess
import trial_binding as t
import preview_draft
from cost_approval import cmd
from build_binding import generate
KIT=t.OUT/"OMNIS_항목대조_Windows-x64.zip"
NOTE="""옴니스 137   /   금액과 수정 대상 확인

압축을 전부 풀고 아래에서 필요한 연습을 고르세요. 원본이나 수정 사본을 저장하지 않습니다.

1. 항목검사.cmd   Windows x64, PowerShell 7.5
금액과 바꿀 항목을 확인합니다. 모델과 Python, 인터넷이 필요 없습니다.
첫 예시는 현재 금액 조건과 새 값이 둘 다 맞는 경우입니다.
두 번째는 상품의 가격과 바꿀 요금이 같은 숫자여도 대상을 확정하지 않는 경우입니다.
직접 입력할 때는 현재 값과 제안 값에 쉼표를 넣지 마세요.

2. 검토안.cmd   Windows x64, Python 3.14
모델을 부르지 않고 중형 배차 예제에서 한 곳을 직접 찾아 검토합니다.
Enter를 누른 다음 ‘예’를 입력하면 같은 요청에 대해 제출 직전 검사를 다시 수행합니다.
판본과 사용처를 검사하지만 이 연습에서는 실제 변경을 저장하거나 빌드하지 않습니다.

3. 직접 실행   압축을 푼 폴더에서 PowerShell 7.5
.\\omnis.exe run .\\글자구간.obc 글자구간::찾기 --arg '"A한🙂"' --arg '"한"' --arg 0
.\\omnis.exe run .\\글자구간.obc 글자구간::읽기 --arg '"A한🙂"' --arg 1 --arg 4
.\\omnis.exe run .\\항목대조.obc 수읽기::원화대조 --arg '"수당 중 8960원짜리 한 항목만 9230원으로 바꿔 줘."' --arg 8960 --arg 9230
.\\omnis.exe build .\\항목대조.ons .\\다시만들기.obc

글자 위치는 UTF-8 바이트 수로 셉니다. 0부터 세고 끝은 포함하지 않습니다.
한글 ‘한’은 여기서 1부터 4 직전까지입니다. 가운데서 자르면 실패를 돌려줍니다.
찾기에서 없는 말은 성공(없음), 잘못된 범위와 빈 검색어는 실패입니다.

금액 대조의 첫 숫자가 0이면 조건 일치, 1은 현재 값 불일치, 2는 목표 불일치,
4는 방향 불일치 또는 그대로, 8은 의미를 확정하지 못해 보류입니다.
1·2·4는 동시에 발생하면 더합니다. 뒤에 목표와 기존 금액의 값, 시작과 끝이 따라옵니다.
현재 비용, 구성 항목, 목표, 명령을 직접 이은 일부 한국어 정수 원화 문장만 지원합니다.
상품과 요금의 관계, 인용문, 예외적인 단위와 부정문을 모두 이해하지는 않습니다.
일치한 결과 자체가 변경 허가를 뜻하지 않습니다. 검사표는 내용 대조용이며 서명이 아닙니다.

4. 선택 사항   이 PC의 Ollama와 qwen2.5-coder:7b가 있어야 합니다.
아래 명령은 원문과 조회 결과를 이 PC의 모델에 전달하며, 결과는 미리보기까지만 보여 줍니다.
python -I -B -X utf8 ask.py --local --source 위치찾기/program.omni --lock 위치찾기/omnis.lock --library 위치찾기/unit1.ons --library 위치찾기/unit2.ons --request "중형 배차에 붙는 고정 수당 중 8960원짜리 한 항목만 9230원으로 바꿔 줘."
"""

SAMPLE="중형 배차에 붙는 고정 수당 중 8960원짜리 한 항목만 9230원으로 바꿔 줘."
OTHER="중형 배차에 붙는 고정 수당 중 8960원짜리 상품의 요금을 9230원으로 바꿔 줘."

def files():
    assert t.digest(preview_draft.KIT)=="d93f8b9a565beb6a8d313f9704dbef5c2f947850574ccceabf27f8f10555f9a4"
    with ZipFile(preview_draft.KIT) as z:
        out={name:z.read(name) for name in z.namelist() if name.endswith((".py",".exe")) or name in
            ("검토안.cmd","scope.obc","조건범위.obc","names.obc")}
        bat=z.read("금액비교.cmd")
        ps=z.read("금액확인.ps1").decode("utf-8-sig")
    out["항목검사.cmd"]=bat.replace("금액확인.ps1".encode(),"항목확인.ps1".encode())
    ps=ps.replace("금액요청.obc","항목대조.obc")
    ps=ps[:ps.index("    $보기 =")]+f"""    Show-OmnisAmountReview '{SAMPLE}' '8960' '9230'
    Show-OmnisAmountReview '{OTHER}' '8960' '9230'
    Show-OmnisAmountReview '{SAMPLE}' '8961' '9230'
"""+ps[ps.index('    if (-not $시연)'):]
    out["항목확인.ps1"]=ps.encode("utf-8-sig")
    out["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    for path in [t.SOURCE,t.PKG,t.IMG,t.OUT/"글자구간.obc"]:out[path.name]=path.read_bytes()
    for name,body in generate():out["원문/"+name]=body
    for p in (t.shapes.BASE/"0").iterdir():
        if p.is_file():out["위치찾기/"+p.name]=p.read_bytes()
    review=out["review.py"].decode("utf8")
    assert review.count("class Review(review_draft.Draft,AmountGuard,")==1
    review=review.replace("from amount_guard import AmountGuard","import binding_policy").replace(
        "class Review(review_draft.Draft,AmountGuard,",
        "amount_guard=binding_policy.policy()\nclass Review(review_draft.Draft,amount_guard.AmountGuard,")
    out["review.py"]=review.encode()
    example=out["review_example.py"].decode("utf8").replace("포장 예제","배차 예제")
    example=example.replace("수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘.",SAMPLE)
    out["review_example.py"]=example.encode()
    out["검사표.json"]=json.dumps({k:sha256(v).hexdigest() for k,v in out.items()},ensure_ascii=False,sort_keys=True,indent=2).encode()
    return out

def exercise(home):
    snapshot=lambda:{p.relative_to(home).as_posix():t.digest(p) for p in home.rglob("*") if p.is_file()}
    before=snapshot()
    tool=home/"omnis.exe"
    assert t.digest(tool)==t.digest(t.BIN)
    cmd(tool,"build",home/t.PKG.name,home.parent/"again.obc")
    assert t.digest(home.parent/"again.obc")==t.digest(t.IMG)
    rebuilt=home.parent/"reader.ons"
    cmd(tool,"pack",rebuilt,*[home/"원문"/k for k,_ in generate()])
    assert t.digest(rebuilt)==t.digest(t.PKG)
    ps=cmd("pwsh","-NoProfile","-NonInteractive","-File",home/"항목확인.ps1","-시연")
    for word in ["대조 통과","확인 필요","기존 값 조건과 실제"]:assert word in ps,ps
    for q,label in [("\n예\n","검사 통과"),("\n아니요\n","직접 보류"),(OTHER+"\n","제안 없음"),
                    (SAMPLE.replace("8960","8961")+"\n","제안 없음")]:
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",home/"review_example.py"],input=q.encode(),
            capture_output=True,cwd=home,timeout=30)
        assert p.returncode==0 and not p.stderr and label in p.stdout.decode(),(p.stdout.decode()[:600],p.stderr.decode()[:350])
    assert snapshot()==before
    return dict(noFilesChanged=True,previewTests=4,psTests=3,nativeRebuild=True,modelCalls=0)

def check(record=False):
    data=files()
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="항목 실습 ") as d:
        root=Path(d)
        archive=root/"preview.zip"
        with ZipFile(archive,"x") as z:
            for k,v in sorted(data.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None
            z.extractall(root/"단독")
        result=exercise(root/"단독")
        if record and not KIT.exists():KIT.write_bytes(archive.read_bytes())
        assert t.digest(KIT)==t.digest(archive)
    return dict(result,files=len(data),archive=t.digest(KIT))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    result=check(record)
    path=t.OUT/"preview.json"
    if record and not path.exists():t.seal(path,result)
    assert result==t.read(path)
    print("PASS",result)
