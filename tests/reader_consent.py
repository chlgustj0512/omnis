"""A native offline source-evidence tool. Never fed back into the live comparison."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,sys,subprocess,re
from test_row_stream import pin
from cost_approval import cmd,OLD
from trial_consent import ROOT,BIN,OUT,SUITE,read,digest,seal,gate,last

MODULES=[gate.RULE,ROOT/"src/tools/문장단서.omni",ROOT/"src/tools/요청판독.omni"]
SCRIPT=ROOT/"src/tools/문장단서.ps1"
ZIP=OUT/"OMNIS_문장단서_Windows-x64.zip"
README=r"""옴니스 · 변경 요청의 어느 말에 조건이 붙었나

이 도구는 앞선 실험의 문제를 살펴보고 만든 별도 개발판입니다. 실험 기록에는 사용하지 않았습니다.
압축을 모두 풀고 문장보기.cmd를 실행하세요. Windows x64, PowerShell 7.5에서 점검했습니다.
문장을 나누고 근거를 찾고 판단을 내리는 부분은 옴니스 원문 세 파일로 만들었습니다.
Python과 AI 모델, 네트워크는 필요 없습니다. PowerShell은 실행과 표시만 담당합니다.
화면의 예시를 비교한 뒤 원하는 문장을 입력해 보세요. 예를 들어 다음과 같습니다.

회원이 동의할 때만 붙는 요금을 지금 올려 줘.
회원이 동의할 때만 요금을 올려 줘.

직접 원문 위치도 보려면 PowerShell에서 아래 명령을 사용하세요.
.\문장단서.ps1 -요청 '고객이 동의하면 붙는 금액을 지금 바꿔 줘.' -자세히

옴니스 실행기에 요청을 직접 전달할 수도 있습니다.
.\omnis.exe run .\요청판독.obc 변경조건::해설 --arg '"고객이 동의하면 그때 고쳐 줘."'
.\omnis.exe run .\요청판독.obc 변경조건::나누기 --arg '"같은 English 말. 두 번째."'
.\omnis.exe build .\요청판독.ons .\재빌드.obc

시작과 끝은 원문의 UTF-8 바이트 위치입니다. 처음은 0이고 끝은 포함하지 않습니다.
문장을 1부터 셉니다. 마침표·느낌표·물음표·세미콜론·줄바꿈·。로 나누며
쉼표와 공백으로도 어절을 나눕니다. 문장부호가 포함된 숫자나 인용문은 정확히 분석하지 못합니다.
띄어쓰기와 표현이 사전에 없으면 잘못 읽을 수 있습니다.
‘변경 시점 단서 미발견’은 승인이 아닙니다. 이 도구는 후보 검토용으로만 사용하세요.
원문은 각 .omni 파일, 고정 식별자가 붙은 묶음은 요청판독.ons입니다.
검사표는 파일 변경 확인용이며 배포자의 신원을 증명하는 서명은 아닙니다.
"""

def render(folder):
    paths=[]
    for i,p in enumerate(MODULES):
        file=folder/p.name
        file.write_bytes(pin(p.read_text("utf8"),"consent-native-reader",i,i==0).encode())
        paths.append(file)
    pkg,img=folder/"요청판독.ons",folder/"요청판독.obc"
    cmd(BIN,"pack",pkg,*paths)
    cmd(BIN,"build",pkg,img)
    original=folder/"rule.ons"
    cmd(BIN,"pack",original,paths[0])
    a,b=read(original),read(pkg)
    assert a["packageId"]==b["packageId"] and a["revision"]!=b["revision"]
    nodes={r["id"]:r for r in b["nodes"]}
    assert all(nodes[r["id"]]==r for r in a["nodes"])
    assert len(nodes)==len(b["nodes"])
    # The previous host must produce exactly the same program.
    (folder/"older").mkdir()
    before=folder/"older"/pkg.name
    cmd(OLD,"pack",before,*paths)
    cmd(OLD,"build",before,folder/"prior.obc")
    assert digest(pkg)==digest(before) and digest(img)==digest(folder/"prior.obc")
    return pkg,img,len(nodes),len(a["nodes"])

def reference(text):
    hits=[]
    n=0
    stop=True
    for item in re.finditer(r"[^\x00-\x20,。.!?;\u3000]+|[。.!?;\n\r]+",text):
        token=item.group()
        if token[0] in "。.!?;\n\r":
            stop=True
            continue
        if stop:n+=1
        stop=False
        hits.append((token,len(text[:item.start()].encode()),len(text[:item.end()].encode()),n))
    return hits

def check_native(tool,img):
    def run(method,q):
        return cmd(tool,"run",img,"변경조건::"+method,"--arg",json.dumps(q,ensure_ascii=False))
    corpus=["","  ","이것은 한글 test","..a. b; c! d?","😀 가나다, Café。Z","\t🐳  🧊\r\n漢字　2026",
            "1..2.0 9,000", "앞말?\n...  .다음줄", "  e\u0301\r\n겨울.봄 。 끝  ","가"*180]
    prompts=[r["steps"][0]["request"] for r in read(SUITE)["cases"]]
    quoted=0
    for text in corpus+prompts:
        raw=run("나누기",text)
        assert raw.startswith("성공("),raw[:180]
        actual=[(q,int(a),int(b),int(n)) for q,a,b,n in re.findall(r'내용: "([^"]+)", .?시작.?: (\d+), 끝: (\d+), 문장: (\d+)',raw)]
        assert actual==reference(text),(raw,text)
        assert all(text.encode()[a:b].decode()==s for s,a,b,_ in actual)
        quoted+=len(actual)
    assert json.loads(run("요약","  "))[1]=="E_EMPTY"
    results=[]
    for i,text in enumerate(prompts):
        result=json.loads(run("요약",text))
        assert result[0] in ("변경 시점 단서 미발견","기능 동작 조건","시점 확인 필요","보류 표현 발견")
        assert all(s in text or s.startswith("앞 문장") for s in result[1:])
        results.append(dict(case=i+1,summary=result))
    assert results[1]["summary"][0]=="기능 동작 조건" and results[1]["summary"][1].startswith("앞 문장")
    assert all(results[k-1]["summary"][0]=="시점 확인 필요" for k in (22,26,27))
    adversarial=["위원장에게 재가를 얻고 나서 금액을 조정해 줘.","우선 보류해. 고객이 동의하면 붙는 요금을 지금 수정해 줘.",
        "누군가 동의하면 그때 청구되는 금액을 올려 줘.","회원이 동의하면 나오는 기능이야. 다음 달에 수정해 줘.",
        "금액은 지금 바꿔 줘. 승인받아야 진행할 수 있어."]
    observed=[dict(text=q,result=json.loads(run("요약",q))) for q in adversarial]
    assert observed[0]["result"][0]=="변경 시점 단서 미발견"
    assert observed[1]["result"][0]=="보류 표현 발견"
    return dict(textChecks=len(corpus)+len(prompts),words=quoted,postTrial=results,limitations=observed)

def check(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="문장 판독 ") as name:
        home=Path(name)
        pkg,img,total,preserved=render(home)
        files={f.name:f.read_bytes() for f in (BIN,pkg,img,SCRIPT)}
        files.update({p.name:(home/p.name).read_bytes() for p in MODULES})
        files["안내.txt"]=README.encode("utf-8-sig")
        # ASCII launcher works independent of console code page.
        files["문장보기.cmd"]=b'@echo off\r\ncd /d "%~dp0" || exit /b 1\r\npwsh -NoProfile -File reader.ps1\r\npause\r\n'
        files["reader.ps1"]=files.pop(SCRIPT.name)
        files["안내.txt"]=files["안내.txt"].replace(SCRIPT.name.encode(),b"reader.ps1")
        files["검사표.json"]=json.dumps({p.name:digest(p) for p in (BIN,img)},ensure_ascii=False).encode()
        archive=home/"test.zip"
        with ZipFile(archive,"x") as z:
            for key,data in sorted(files.items()):
                z.writestr(ZipInfo(key,(2026,12,14,0,0,0)),data,compress_type=ZIP_DEFLATED)
        d=home/"실행"
        with ZipFile(archive) as z:
            assert z.testzip() is None
            z.extractall(d)
        exe=d/BIN.name
        out=d/"독립 재빌드"
        out.mkdir()
        cmd(exe,"pack",out/pkg.name,*[d/p.name for p in MODULES])
        cmd(exe,"build",out/pkg.name,out/img.name)
        assert digest(pkg)==digest(out/pkg.name) and digest(img)==digest(out/img.name)
        tests=check_native(exe,d/img.name)
        args=["pwsh","-NoProfile","-NonInteractive","-File",d/"reader.ps1","-요청"]
        answer=cmd(*args,"화주가 승인한 경우에만 청구되는 항목이야. 지금 비용을 고쳐 줘.","-자세히")
        assert "기능 동작 조건" in answer and "문장: 2" in answer
        assert "시점 확인 필요" in cmd(*args,"심사에서 통과되면 값을 바꿔 줘.")
        (d/img.name).write_bytes(b"invalid")
        assert not cmd(*args,"변경해 줘.",fail=True)
        if record and not ZIP.exists(): ZIP.write_bytes(archive.read_bytes())
        assert digest(ZIP)==digest(archive)
        return dict(developmentOnly=True,modelCalls=0,changesToEditor=0,sha256=digest(ZIP),
                    package=digest(pkg),image=digest(img),nodes=total,preserved=preserved,**tests)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result=check("--record" in sys.argv)
    out=OUT/"reader.json"
    if "--record" in sys.argv:seal(out,result)
    assert read(out)==result
    print("PASS",result["nodes"],result["preserved"],result["textChecks"],result["words"])
