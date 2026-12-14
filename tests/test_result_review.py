"""Advisory diagnostics never silently change which programs can build."""
from pathlib import Path
import json,tempfile
from test_build_record_results import (ROOT,OUT,STAGE,FILES,TOOL,PRIOR,uid,packed,revision,previous,
                                      ok,rejected,compare,digest)

DIRECT=ROOT/"tests/결제비교.omni"
MATCHED=ROOT/"tests/결제대조.omni"
BOTH=["잔액 부족","금액 다름","정상 결제"]

def examples():
    base=DIRECT.read_text(encoding="utf8")
    callee="\n2 함수 결제"+base.split("\n2 함수 결제")[1]
    yield "direct",base,"[거짓, 거짓, 참]",[(i,"=","left") for i in range(3)]
    yield "matched",MATCHED.read_text(encoding="utf8"),BOTH,[]
    def main(expr):return "1 함수 주함수\n1-1 출력 판정\n1-2 반환 "+expr+"\n"+callee
    yield "two",main("결제(1)!=결제(2)"),"참",[(0,"!=","left"),(0,"!=","right")]
    yield "skip",main("거짓 그리고 결제(0)=결제(1)"),"거짓",[]
    yield "ordinal",main("(거짓 그리고 결제(0)=결제(1)) 또는 결과<정수,글자>.성공(1)=결제(2)"),"거짓",[(1,"=","right")]
    yield "wrap",main("있음(결제(0))=있음(결제(1))"),"거짓",[(0,"=","left"),(0,"=","right")]
    yield "observation",main("관측.구조같음(확인(결제(0)),확인(결제(1)))"),"거짓",[(0,"structural_equal","left"),(0,"structural_equal","right")]
    yield "named",("""1 함수 주함수
1-1 출력 판정
1-2 상수 r 값:결제(0)
1-3 상수 같음 값:r=r
1-4 대조 값:r
1-4-1 경우 패턴:성공(금액)
1-4-2 경우 패턴:실패(이유)
1-5 반환 같음
"""+callee),"참",[]
    yield "unreachable",("""1 함수 주함수
1-1 출력 판정
1-2 조건 값:거짓
1-2-1 참일때
1-2-1-1 반환 결제(0)=결제(1)
1-2-2 거짓일때
1-2-2-1 반환 참
"""+callee),"참",[]
    yield "integer",main("일반(1)=일반(0)")+"\n3 함수 일반\n3-1 입력 i 종류:정수\n3-2 출력 정수\n3-3 반환 i\n","거짓",[]
    yield "field",main("접수().r=결제(1)")+"\n3 함수 접수\n3-1 출력 R\n3-2 반환 R(r:결제(0))\n4 묶음 R\n4-1 칸 r 종류:결과<정수,글자>\n","거짓",[(0,"=","left"),(0,"=","right")]

def audit(w,old):
    data={"toolSha256":{k:digest(STAGE/k) for k in FILES},"prior":digest(PRIOR),"programs":{}}
    for tag,src,value,expected in examples():
        p=packed(w,tag,src)
        rev=revision(p);before=digest(p)
        report=json.loads(ok(TOOL,"review-results",p,rev))
        assert report["revision"]==rev and report["analysis"]=="possible"
        sites=report["temporaryCallComparisons"]
        assert [(r["comparison"],r["operator"],r["side"]) for r in sites]==expected,(tag,sites)
        for row in sites:
            helper=tag=="field" and row["side"]=="left"
            assert row["statement"]==uid("1-2",tag)
            assert row["name"]==("접수" if helper else "결제")
            assert row["callee"]==uid("3" if helper else "2",tag)
        if tag in ("direct","matched"):
            path=OUT/("결제비교.ons" if tag=="direct" else "결제대조.ons")
            path.write_bytes(p.read_bytes())
        else:path=p
        compiled=compare(w,old,path,value)
        assert digest(p)==before
        data["programs"][tag]={"report":report,"compiled":compiled,"source":src}
    rejected("E_ARGUMENT",TOOL,"review-results",p)
    rejected("E_ARGUMENT",TOOL,"review-results",p,rev,"--write")
    rejected("E_REVISION",TOOL,"review-results",p,"0"*64)
    rejected("E_PATCH",TOOL,"review-results",DIRECT,rev)
    assert digest(p)==before
    return data
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        OUT.mkdir(exist_ok=True,parents=True)
        report=audit(w,previous(w))
        (OUT/"comparison-review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS comparison review",len(report["programs"]))
