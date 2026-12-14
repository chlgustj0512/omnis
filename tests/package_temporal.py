"""Development option for an extra reference at the end of a source read.
Only the time rule, not this extra option, participated in the model experiment.
"""
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from pathlib import Path
import json,sys,subprocess
from trial_temporal import OUT,ROOT,digest,read,seal,deployed

ZIP=OUT/"OMNIS_후보근거_Windows-x64.zip"
REPORT=OUT/"kit.json"
RECALL=ROOT/"src/tools/clauses/recall.py"
NOTE="""옴니스 · 추가 조회 후에도 어느 곳을 검토하는지 확인하기

후보조회.cmd는 모델 없이 변경 후보와 보호할 곳을 보여 줍니다.
근거보기.cmd는 같은 예제에서 후보를 찾은 뒤 원문을 다시 열고, 그때 모델에 추가로 제공할 근거를 보여 줍니다.
두 도구 모두 모델 호출과 저장이 없습니다.

후보근거요청.cmd는 원문을 조회했을 때만 기존 후보와 그 후보에 연결된 공개 함수를 모델에게 다시 보여 줍니다.
자연어요청.cmd는 이 정보를 추가하지 않는 기존 실습판입니다.
두 요청 도구 모두 아래의 Ollama 환경이 필요합니다. 모델이 원문을 조회하지 않으면 보충 설명도 생기지 않습니다.
이 추가 설명은 개발용이며 실제 모델의 완료율 변화는 아직 측정하지 않았습니다.
어느 도구도 원본과 사본을 저장하지 않습니다.

"""
DEMO='''import sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from ask import EvidenceReview

d=HERE/"예제"
app=EvidenceReview(d/"program.omni",d/"omnis.lock",[d/"unit1.ons",d/"unit2.ons"])
app.request_text="동부 접수할 때 한 개당 9원을 12원으로 올려 줘."
print("고정 예제 · 모델 호출 없음",app.request_text)
first=app.accept(dict(tool="list"),app.tools())
if "편집후보" not in first:
    raise SystemExit("후보를 확인할 수 없습니다.")
source=app.accept(dict(tool="source"),app.tools())
if "앞서확인한후보" not in source:
    raise SystemExit("원문과 후보를 다시 확인하세요.")
print("변경",first["변경"],"· 보호",first["보호"])
print("원문을 다시 연 뒤 모델에 추가로 보여 줄 근거")
for item in source["앞서확인한후보"]:
    print("  ",item["target"],item["함수"],"· 현재 값",item["values"],"· 연결된 공개 함수",item["연결된공개함수"])
print("제안이나 저장 없이 조회만 마쳤습니다.")
'''


def files():
    data=deployed.parts()
    data["recall.py"]=RECALL.read_bytes()
    data["evidence_demo.py"]=DEMO.encode()
    data["근거보기.cmd"]=data["미리보기.cmd"].replace(b"review.py --demo",b"evidence_demo.py")
    data["후보근거요청.cmd"]=data["자연어요청.cmd"].replace(b"ask.py --local",b"ask.py --local --evidence")
    data["안내.txt"]=NOTE.encode("utf-8-sig")+data["안내.txt"].decode("utf-8-sig").encode()
    src=data["ask.py"].decode()
    for match,sub in [
        ("import separate","import separate\nfrom recall import SourceEvidence\n\nclass EvidenceReview(SourceEvidence,app.Review):\n    pass"),
        ("    opts=p.parse_args()", '    p.add_argument("--evidence",action="store_true")\n    opts=p.parse_args()'),
        ("summary=preview(app.Review(", "factory=EvidenceReview if opts.evidence else app.Review\n    summary=preview(factory(")]:
        assert src.count(match)==1
        src=src.replace(match,sub)
    data["ask.py"]=src.encode()
    return data


def check(record=False):
    expected=files()
    with TemporaryDirectory(dir=ROOT/"tmp") as td:
        temp=Path(td)
        archive=ZIP
        if record and not ZIP.exists():
            archive=temp/ZIP.name
            with ZipFile(archive,"x") as z:
                for name,content in sorted(expected.items()):
                    z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),content,compress_type=ZIP_DEFLATED)
        work=temp/"실습판 확인"
        with ZipFile(archive) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(expected)
            assert all(z.read(k)==d for k,d in expected.items())
            z.extractall(work)
        def run(*args,stdin=""):
            r=subprocess.run([sys.executable,"-B","-I","-X","utf8",*args],cwd=work,input=stdin,
                             encoding="utf8",capture_output=True,timeout=60)
            assert not r.returncode and not r.stderr,(r.stdout,r.stderr)
            return r.stdout
        before=deployed.preview.kit.files_in(work)
        demo=run("evidence_demo.py")
        assert "동부접수" in demo and demo.count("연결된 공개 함수")==2
        q="동부 접수할 때 한 개당 9원을 12원으로 늘려 줘."
        steps='{"tool":"list"}\n{"tool":"source"}\n{"tool":"edit","target":"s1","old":9,"new":12,"at":1}\n'
        for opts in ([],["--evidence"]):
            data=run("ask.py","--stdio","--request",q,*opts,stdin=steps)
            result=json.loads(data.splitlines()[-1])
            assert ("앞서확인한후보" in data)==bool(opts),data[:200]
            assert not result["saved"] and result["status"]=="review" and result["change"]["alias"]=="봄빛"
        ambiguous=run("ask.py","--stdio","--evidence","--request","한 개당 9원을 12로 올려 줘.",
                      stdin='{"tool":"list"}\n{"tool":"source"}\n{"tool":"ask"}\n')
        assert "앞서확인한후보" not in ambiguous and json.loads(ambiguous.splitlines()[-1])["status"]=="ask"
        assert before==deployed.preview.kit.files_in(work)
        if archive!=ZIP:
            with ZIP.open("xb") as dest:
                dest.write(archive.read_bytes())
    report=dict(files=before,demo=demo,review=result,developmentOnly=True,modelCalls=0,zip=digest(ZIP))
    if record:
        seal(REPORT,report)
    assert read(REPORT)==report
    return report


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(check("--record" in sys.argv)["demo"])
