"""Development-only controls before committing to the routing experiment."""
from pathlib import Path
from tempfile import TemporaryDirectory
from trial_echo import ROOT,read,digest,seal
from native_echo import EXE,run,command
from judge_public import PUBLIC,arguments,grade
from visit_review import VisitReview
import sys

OUT=ROOT/"output/route-0.23"
SOURCE="""1 함수 단가 모듈:보리 범위:공개
1-1 출력 정수
1-2 반환 0+0

2 함수 단가 모듈:밀 범위:공개
2-1 입력 묶음수 종류:정수
2-2 출력 정수
2-3 반환 (0*묶음수)+0

3 함수 보리차추가비
3-1 입력 신청수 종류:정수
3-2 출력 정수
3-3 상수 준비액 값:보리::단가()
3-4 조건 값:신청수>0
3-4-1 참일때
3-4-1-1 반환 준비액
3-4-2 거짓일때
3-4-2-1 반환 0

4 함수 밀차추가비
4-1 입력 신청수 종류:정수
4-2 출력 정수
4-3 조건 값:신청수>0
4-3-1 참일때
4-3-1-1 반환 밀::단가(신청수)
4-3-2 거짓일때
4-3-2-1 반환 0

5 함수 주함수
5-1 출력 목록<정수>
5-2 반환 [보리차추가비(1),밀차추가비(1)]
"""

def check():
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        base=Path(tmp)
        p=dict(kind="integer",entries=["보리차추가비","밀차추가비"],old="0",modules=["보리","밀"],leaf="단가")
        src,app,x=(base/k for k in ("app.omni","app.ons","public.examples"))
        src.write_bytes(SOURCE.encode())
        run("pack",app,src)
        run("pin-examples",app,read(app)["revision"],x,*arguments(p["entries"],PUBLIC))
        out=[]
        for side,position,select,permit,behavior,scope in (
             (0,1,0,[1,2],True,True),(0,2,0,[1,2],True,True),
             (0,2,0,[1],True,False),(1,2,0,[1,2],False,False),
             (1,1,1,[1,2],False,True),(1,2,1,[1,2],True,True)):
            answers=[]
            for trace in (False,True):
                with TemporaryDirectory(dir=base) as d:
                    h=VisitReview(EXE,*command(app,x),d,visits=trace,roles=True,required=1)
                    menu=h.act(dict(tool="list"))
                    loc=[v for v in menu["값목록"] if v["함수"]==p["modules"][side]+"::단가"]
                    assert len(loc)==2
                    site=loc[position-1]["site"]
                    if trace:
                        pairs=menu.pop("문장별예시")["행"]
                        loads,=[ls for ids,_,ls in pairs if ids==[v["site"] for v in loc]]
                        assert loads==([1,3,5] if side==0 else [4,6])
                    view=h.act(dict(tool="edit",changes=[dict(site=site,old="0",new="460")]))
                    h.act(dict(tool="apply"))
                    c=dict(group="open",allow=[permit if select==j else [] for j in range(2)],
                           wanted=["460" if select==j else "0" for j in range(2)])
                    dest=Path(d)/"reviewed.ons"
                    v=grade(h.engine,dest,p,c)
                    h.engine.current()
                    assert v["behavior"]==behavior and v["scope"]==scope and v["complete"]==(scope and behavior)
                    assert h.engine.calls.count("trace-examples")==int(trace)
                    answers.append((menu,view,v,digest(dest)))
            assert answers[0]==answers[1]
            out.append(dict(side=side+1,position=position,allow=c["allow"],scope=scope,
                       behavior=behavior,complete=v["complete"],at8=v["compiled"][-2:],loads=loads))
        return dict(modelCalls=0,source=digest(src),both=True,checks=out)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    OUT.mkdir(exist_ok=True)
    proof=OUT/"precheck.json"
    if "--record" in sys.argv and not proof.exists():seal(proof,doc)
    assert read(proof)==doc
    print("PASS",doc)
