"""Post-experiment read-only reader with an isolated fix for temporal phrases."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import json,subprocess,sys
import preview_delivery as preview
import trial_clauses as t
from trial_clauses import OUT,ROOT,digest,seal,read

ZIP=OUT/"OMNIS_요청해석_Windows-x64.zip"
REPORT=OUT/"kit.json"
UI=t.SOURCE.with_name("sites.py")
NOTE="""옴니스 · 바꿀 곳 찾기 실험판

압축을 모두 풀고 후보조회.cmd를 열어 요청을 입력하세요.
Windows x64와 Python 3.14에서 검사했습니다. 후보 조회에는 모델이나 인터넷이 필요 없습니다.
실행 예제는 동부와 서부 두 가지 접수 방식에 대한 프로그램입니다.
모든 조회와 미리보기에서 원문과 사본을 저장하지 않습니다.

예시
한 개당 9원을 12원으로 늘려 줘. 동부에서만 쓰는 항목이야.
동부 접수는 유지하고 서부에서만 쓰는 항목을 8원으로 줄여 줘.
서부만 올린다는 건 취소야. 어느 쪽으로 할지 정하지 않았어.

후보 조회는 변경할 곳과 유지할 곳, 직접 부르는 함수와 지금 값을 보여 줍니다.
무엇을 몇으로 고칠지 보장하지 않습니다. 실제 변경 완료율 계산에 넣지 않습니다.

이미 만든 두 꾸러미의 프로젝트를 조회하려면 이 폴더에서 아래 명령을 사용하세요.
python -I -B -X utf8 sites.py --request "동부만 12원으로 올려 줘." --source 예제/program.omni --lock 예제/omnis.lock --library 예제/unit1.ons --library 예제/unit2.ons

미리보기.cmd는 고정한 예제를 실행합니다.
자연어요청.cmd는 요청과 조회한 코드를 이 PC의 127.0.0.1 포트 11434로 보냅니다.
해당 로컬 서비스를 신뢰하고 Ollama와 qwen2.5-coder:7b를 설치한 경우에만 사용하세요.
자동으로 설치하거나 다운로드하지 않습니다.

본시험 이후 '출발할 때' 같은 시점 표현에 대한 보류 규칙을 보완한 판입니다.
모든 한국어 표현을 인식하지 못합니다. 제안을 사용하기 전에 실제 사용처를 확인하세요.
"""


def adjusted():
    original=t.SOURCE.read_text("utf8")
    # In particular, never turn '변경할 때' or a cancelled request into
    # an unconditional write merely because the request also names a role.
    pattern=r"(?:하는|할|한다면|하면)\s*(?:경우|때|어때)"
    replacement=(r"(?:하는|한다면|하면)\s*(?:경우|때|어때)|할\s*(?:경우|어때)|"
                 r"(?:변경|수정|조정|적용|제외|인상|인하|설정|취소|갱신|추가)할\s*때|"
                 r"(?:바꾸|늘리|줄이|고치|올리|내리|높이|낮추)(?:면|는\s*경우)")
    assert original.count(pattern)==1
    return original.replace(pattern,replacement).encode()


def parts():
    data=preview.parts()
    assert digest(preview.ZIP)==read(preview.BASE/"verification.json")["zip"]
    data["usage_focus.py"]=t.reader()+b"\nfrom phrases import resolve\n"
    data["phrases.py"]=adjusted()
    data["sites.py"]=UI.read_bytes()
    data["안내.txt"]=NOTE.encode("utf-8-sig")
    data["후보조회.cmd"]=data["미리보기.cmd"].replace(b"review.py --demo",b"sites.py")
    assert b"sites.py" in data["후보조회.cmd"]
    return data


def check(record=False):
    data=parts()
    with TemporaryDirectory(dir=ROOT/"tmp") as td:
        w=Path(td)
        p=w/"읽기 전용 실습"
        archive=ZIP
        if record and not ZIP.exists():
            archive=w/ZIP.name
            with ZipFile(archive,"x") as z:
                for name,content in sorted(data.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),content,compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(data)
            assert all(z.read(k)==v for k,v in data.items())
            z.extractall(p)
        old=preview.kit.files_in(p)
        def invoke(*args,text=""):
            proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",*args],cwd=p,
                                input=text,encoding="utf8",capture_output=True,timeout=80)
            assert not proc.returncode,(proc.stdout,proc.stderr)
            return proc.stdout
        assert "9 → 12" in invoke("review.py","--demo")
        q="한 개당 9원을 12원으로 늘려 줘. 동부에서만 쓰는 항목이야."
        trials=[]
        for request,side in [(q,"동부"),("동부 접수는 유지하고 서부에서만 쓰는 항목을 8원으로 줄여 줘.","서부"),
                ("동부 접수할 때 9원인 항목을 12원으로 변경해.","동부"),
                ("동부는 유지하고 동부만 12로 올려",None),("동부로 변경할 때 12원으로 조정해.",None),
                ("동부만 올린다는 건 취소야.",None),("양쪽을 다 12로 올려 줘.",None),
                ("동부를 12로 변경하지 마.",None),("동부의 요금을 높이면 어떨까?",None)]:
            reply=json.loads(invoke("sites.py","--json","--request",request))
            assert not reply["saved"]
            if side:
                assert reply["status"]=="found" and side in reply["change"] and side not in reply["keep"],reply
                assert all(row["values"]==[9] for row in reply["candidates"])
            else:
                assert reply["status"]=="ask",reply
            trials.append(dict(request=request,response=reply))
        feedback=invoke("ask.py","--stdio","--request",q,text='{"tool":"list"}\n{"tool":"edit","target":"s1","old":9,"new":12,"at":1}\n')
        last=json.loads(feedback.splitlines()[-1])
        assert last["status"]=="review" and not last["saved"] and last["change"]["alias"]=="봄빛"
        assert old==preview.kit.files_in(p)
        # Diagnostic only: historical fixtures never contribute new model wins.
        checks=[]
        projects=read(t.PROJECTS)["projects"]
        cases=read(t.SUITE)["cases"]
        for i in [6,14,16,17,18,19]:
            src,lock,*libs=t.literal.paths(t.BASE/str(i))
            request=cases[i]["steps"][0]["request"]
            reply=json.loads(invoke("sites.py","--json","--request",request,"--source",src,"--lock",lock,
                                     *[v for path in libs for v in ("--library",path)]))
            assert reply["status"]==("found" if i<16 else "ask"),reply
            if i<16:
                side=cases[i]["side"]
                assert reply["change"]=="앱::"+projects[i]["roles"][side]
                assert {r["function"] for r in reply["candidates"]}=={
                    projects[i]["names"][side]+"::"+projects[i]["branches"][side][j][0] for j in cases[i]["allow"]}
            assert t.literal.files(t.BASE/str(i))==projects[i]["files"]
            checks.append(dict(case=i+1,reply=reply))
        assert old==preview.kit.files_in(p)
        if archive!=ZIP:
            with ZIP.open("xb") as dest:
                dest.write(archive.read_bytes())
    report=dict(zip=digest(ZIP),files=old,developmentOnly=True,stored=False,tests=trials,postTrial=checks,simulation=last)
    if record:
        seal(REPORT,report)
    assert read(REPORT)==report
    return report


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv)["zip"])
