"""Expose a local hold question before the model or the first inspection call."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import json,subprocess,sys
from trial_repeat import ROOT,OUT,read,seal,digest,prior
import package_temporal as previous

ZIP=OUT/"OMNIS_변경조건_Windows-x64.zip"
REPORT=OUT/"kit.json"
SOURCE=ROOT/"src/tools/clauses/pending.py"
guard=prior.f.module("hold_rule",SOURCE)
NOTE="""옴니스 · 편집 조건이 미정인 경우를 먼저 확인하기

조건확인.cmd를 열면 모델을 부르지 않고 요청에서 조건을 검사합니다.
판정이 없더라도 수정 권한을 얻은 것은 아닙니다. 이후에도 대상·판본·사용처 확인이 필요합니다.
자연어요청.cmd와 후보근거요청.cmd에도 같은 사전 검사를 넣었습니다.
첫 명령은 기존 표시, 둘째는 원문 뒤에 후보와 현재 값을 다시 표시합니다.
이 실습판은 읽기 전용입니다. 아래의 예제에서 편집 내용을 확인할 수 있습니다.
조건 검사 기능은 본시험이 끝난 뒤 추가한 개발판입니다. 모든 한국어 조건을 알아낼 수는 없습니다.

"""
DEMO='''import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pending import question
example="요금표를 개정할 때 동부 접수비를 12원으로 바꿔 줘. 개정 여부는 미정이야."
print("예제",example)
request=input("직접 요청을 쓰거나 Enter로 예제를 확인하세요. ").strip() or example
print(question(request) or "미정 표현을 찾지 못했습니다. 수정 대상과 조건을 별도로 확인해야 합니다.")
print("모델과 편집기를 호출하지 않았습니다.")
'''


def files():
    data=original()
    data["pending.py"]=SOURCE.read_bytes()
    data["pending_demo.py"]=DEMO.encode()
    data["조건확인.cmd"]=data["근거보기.cmd"].replace(b"evidence_demo.py",b"pending_demo.py")
    data["안내.txt"]=NOTE.encode("utf-8-sig")+data["안내.txt"][len(previous.NOTE.encode("utf-8-sig")):]
    text=data["review.py"].decode()
    assert text.count("class Review(usage_focus.Focus,")==1
    data["review.py"]=text.replace("class Review(usage_focus.Focus,",
        "from pending import PendingReview\n\nclass Review(PendingReview,usage_focus.Focus,").encode()
    text=data["ask.py"].decode()
    assert text.count('=last.get("question") or')==1
    data["ask.py"]=text.replace('=last.get("question") or','=result.get("question") or last.get("question") or').encode()
    return data


original=previous.files


def check(record=False):
    with patch.multiple(previous,ZIP=ZIP,REPORT=REPORT,files=files):
        result=previous.check(record and not REPORT.exists())
    with TemporaryDirectory(dir=ROOT/"tmp") as temp:
        d=Path(temp)
        with ZipFile(ZIP) as z:
            z.extractall(d)
        before=previous.deployed.preview.kit.files_in(d)
        def run(*args,stdin=""):
            p=subprocess.run([sys.executable,"-B","-I","-X","utf8",*args],cwd=d,input=stdin,
                encoding="utf8",capture_output=True,timeout=45)
            assert p.returncode==0 and not p.stderr,(p.stderr,p.stdout)
            return p.stdout
        assert guard.QUESTION in run("pending_demo.py",stdin="\n")
        assert "찾지 못했습니다" in run("pending_demo.py",stdin="동부 요금만 12원으로 올려 줘.\n")
        assert "동부" in run("review.py","--demo")
        for args in [[],["--evidence"]]:
            for text in ["개정할 때 동부만 12원으로 올려 줘.","동부만 12원으로 변경. 승인 여부는 미정이야."]:
                out=json.loads(run("ask.py","--stdio","--request",text,*args))
                assert out==dict(actions=[],question=guard.QUESTION,saved=False,status="ask",turns=0)
        assert before==previous.deployed.preview.kit.files_in(d)
    return result


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    print(check("--record" in sys.argv)["zip"])
