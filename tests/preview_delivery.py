"""Read-only preview addendum, separately versioned after the measured experiment."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import json,subprocess,sys
import package_guide as kit
import trial_guide as t
from trial_guide import OUT as OLD, ROOT, SRC, digest, read, seal, driver

BASE=ROOT/"output/guide-preview-0.23"
ZIP=BASE/"OMNIS_자연어미리보기_Windows-x64.zip"
APP=SRC.parent/"preview/ask.py"
NOTE="""옴니스 · 자연어 요청 미리보기 실험판

이 도구는 변경을 제안하고 영향을 받는 함수를 보여 줍니다. 원본이나 사본을 저장하지 않습니다.
테스트된 환경은 Windows x64와 Python 3.14입니다.

모델 없이 확인하려면 압축을 푼 뒤 미리보기.cmd를 여세요. 고정한 예제입니다.

직접 입력하려면 PC의 Ollama 로컬 서비스와 설치된 qwen2.5-coder:7b가 필요합니다.
자연어요청.cmd를 열고 요청을 입력하세요. 입력 전에는 모델을 호출하지 않습니다.
예제에서 동부와 서부의 금액은 한 개당 각각 9원짜리 세 항목의 합입니다.
두 곳 중 한 쪽의 전용 금액 한 곳만 바꿀 수 있습니다.

예시  동부만 한 개당 9원을 12원으로 올려 줘.

명령으로 실행하는 방법

python -I -B -X utf8 ask.py --local --request "동부만 한 개당 9원을 12원으로 올려 줘."

직접 만든 두 꾸러미의 프로젝트를 쓰려면 위 명령에 다음 경로 인자를 모두 붙입니다.

--source 예제/program.omni --lock 예제/omnis.lock --library 예제/unit1.ons --library 예제/unit2.ons

요청과 조회한 내용은 이 PC의 127.0.0.1 포트 11434에서 동작하는 서비스에만 보냅니다.
해당 서비스를 신뢰하는 경우에만 사용하세요. 별도의 자동 모델 설치나 다운로드는 없습니다.
원하는 내용과 다른 제안이 나올 수 있습니다. 실제 적용 전에 사용처와 동작을 확인하세요.
실험용 입력 형식은 조회와 수정을 분리합니다. 개발용 예제 검증은 일반 성공률을 뜻하지 않습니다.
이전 방식은 118번 본시험 실습판에 별도로 남겨 두었습니다.
"""

LIVE=r"""
from pathlib import Path
import http.client as api
import sys,runpy,json
from unittest.mock import patch
entry,port=sys.argv[1:3]
sys.argv=[entry,*sys.argv[3:]]
connection=api.HTTPConnection
requests=[]
def local(host,number,*args,**kwargs):
    assert host=="127.0.0.1" and number==11434
    return connection(host,int(port),*args,**kwargs)
with patch.object(api,"HTTPConnection",local):
    runpy.run_path(entry,run_name='__main__')
"""


def parts():
    assert digest(kit.ZIP)==read(OLD/"verification.json")["zip"]
    with ZipFile(kit.ZIP) as z:
        data={n:z.read(n) for n in z.namelist()}
    # Do not ship the previous save interface as an alternate way into this kit.
    review=data.pop("review.py").decode()
    base=review[:review.index("    def publish(")]
    helpers=review[review.index("class Help("):review.index("def main():")]
    demo='''if __name__=="__main__":
    import ask
    d=HERE/"예제"
    r=ask.preview(Full(d/"program.omni",d/"omnis.lock",[d/"unit1.ons",d/"unit2.ons"]),EXAMPLE,example)
    c=r["change"]
    print("고정 예제 · 모델 사용 없음",EXAMPLE)
    print(c["alias"]+"::"+c["function"],c["old"],"→",c["new"])
    print("제안만 표시했습니다. 원본과 사본을 저장하지 않았습니다.")
'''
    data["review.py"]=(base+helpers+demo).encode()
    data["안내.txt"]=NOTE.encode("utf-8-sig")
    data["자연어요청.cmd"]=data["미리보기.cmd"].replace(b"review.py --demo",b"ask.py --local")
    data["ask.py"]=APP.read_bytes()
    data["separate.py"]=(SRC/"separate.py").read_bytes()
    return data


def check(live=False):
    data=parts()
    if live and not ZIP.exists():
        with ZipFile(ZIP,"x") as z:
            for name,d in sorted(data.items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),d,compress_type=ZIP_DEFLATED)
    with TemporaryDirectory(dir=ROOT/"tmp") as td:
        p=Path(td)/"실습"
        with ZipFile(ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist())==sorted(data)
            assert all(z.read(k)==v for k,v in data.items())
            z.extractall(p)
        old=kit.files_in(p)
        def invoke(*args,text="",rc=0):
            proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",*args],cwd=p,
                                 input=text,encoding="utf8",capture_output=True,timeout=360)
            assert proc.returncode==rc,(proc.stdout,proc.stderr)
            return proc.stdout
        demo=invoke("review.py","--demo")
        assert "9 → 12" in demo
        request="동부만 한 개당 9원을 12원으로 올려 줘."
        args=["ask.py","--stdio","--request",request]
        def pipe(*responses):
            output=invoke(*args,text="".join(json.dumps(r)+"\n" for r in responses))
            rows=list(map(json.loads,output.splitlines()))
            assert all("oneOf" in r["format"] for r in rows[:-1])
            assert not rows[-1]["saved"]
            return rows[-1]
        listing=dict(tool="list")
        rejected=pipe(*[dict(listing,target="s1",old=9,new=12,at=1)]*4)
        assert rejected["actions"]==["invalid"]*4 and rejected["status"]=="limit"
        assert "질문" not in rejected["reason"]
        assert pipe(*[listing]*4)["status"]=="limit"
        assert pipe(listing,dict(tool="ask"))["status"]=="ask"
        edit=pipe(listing,dict(tool="edit",target="s1",old=9,new=12,at=1))
        assert edit["status"]=="review" and edit["change"]["alias"]=="봄빛"
        invoke(*args,"--copy-to","denied",rc=2)
        path=BASE/"local.json"
        if live:
            assert not path.exists()
            runner=Path(td)/"service.py"
            runner.write_text(LIVE,"utf8")
            with driver.old.server() as tags:
                assert tags[t.MODEL]==t.protocol()["hash"]
                port=driver.model_trials.SERVER.rsplit(":",1)[-1]
                text=invoke(runner,p/"ask.py",port,"--local","--request",request)
            assert "사본도 저장하지 않았습니다" in text and old==kit.files_in(p)
            seal(path,dict(model=tags[t.MODEL],zip=digest(ZIP),request=request,output=text,saved=False,
                           privateLoopback=True,developmentOnly=True))
            print(text)
        record=read(path)
        assert record["request"]==request and record["zip"]==digest(ZIP) and record["model"]==t.protocol()["hash"]
        assert old==kit.files_in(p)
        evidence=ROOT/"build/guide/local.json"
        assert read(evidence)["zip"]==digest(kit.ZIP)
        if live:
            seal(BASE/"earlier.json",read(evidence))
        assert read(BASE/"earlier.json")==read(evidence)
        result=dict(zip=digest(ZIP),base=digest(kit.ZIP),test=digest(Path(__file__)),files=old,
                    modelEvidence=digest(path),earlier=digest(BASE/"earlier.json"),malformed=rejected,preview=edit)
        if live:
            seal(BASE/"verification.json",result)
        assert result==read(BASE/"verification.json")
        print("PASS",len(old),digest(BASE/"verification.json"))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    check("--live" in sys.argv)
