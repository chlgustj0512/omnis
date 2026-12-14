"""Development-only tool policy and example tests. Never count these as model completions."""
from tempfile import TemporaryDirectory
from pathlib import Path
import json,sys
from judge_scalar import EXE,ROOT,OUT,v
from test_scalar import DEMO,cli
from value_review import Review,Check,Observation,observations,fingerprint

RULE=ROOT/"src/values/동작대조.omni"
IMAGE=OUT/"동작대조.obc"

def check():
    errors=[]
    def rejected(code,f,*args):
        try:f(*args)
        except v.Reject as ex:assert str(ex)==code,(ex,code)
        else:raise AssertionError(code)
        errors.append(code)
    def commands(session):
        return {s for form in session.schema()["oneOf"] for s in form["properties"]["tool"]["enum"]}
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        w=Path(tmp)
        before=fingerprint(DEMO)
        folder=w/"standalone"
        folder.mkdir()
        rebuilt=folder/IMAGE.name
        cli("build",RULE,rebuilt)
        assert fingerprint(IMAGE)==fingerprint(rebuilt)
        ref=w/"reference.omni"
        ref.write_bytes('1 함수 예시\n1-1 출력 목록<글자>\n1-2 반환 ["대기","준비"]\n'.encode())
        image=w/"reference.obc"
        cli("build",ref,image)
        target,=observations(cli,image,[Check("예시",(),"보존")])
        goal=Observation(target["type"],target["state"])
        rev=json.loads(DEMO.read_bytes())["revision"]
        rules=[Check("첫화면",(),"변경",goal),Check("두번째화면",(),"보존"),Check("알림",(),"보존")]
        def make(checks=rules,scope=None):
            return Review(EXE,IMAGE,DEMO,rev,checks,scope=scope)
        def act(index,new="준비"):
            return dict(tool="preview",site=index,old="대기",new=new)
        initial={"list","source","ask"}
        session=make()
        assert commands(session)==initial
        rejected("E_UNAVAILABLE",session.respond,act(1))
        rejected("E_TOOL",session.respond,dict(act(1),tool="edit"))
        rejected("E_TOOL",session.respond,dict(act(1),expected=goal))
        response=session.respond(dict(tool="list"))
        assert commands(session)==initial|{"preview"}
        def site(owner,n):
            cand,=[r for r in response["값목록"] if r["함수"]==owner and r["순번"]==n]
            return cand["site"]
        correct=site("새벽::초기값",2)
        wrong=site("정오::초기값",2)
        right=session.respond(act(correct))
        other=session.respond(act(wrong))
        mismatch=session.respond(act(correct,"준비중"))
        assert right["verifiedExamples"] and all(x["previewOnly"] for x in (right,other,mismatch))
        assert not other["verifiedExamples"] and not mismatch["verifiedExamples"]
        assert [x["verdict"] for x in other["checks"]]==['실패("E_NO_CHANGE")','실패("E_KEEP")','성공(거짓)']
        assert mismatch["checks"][0]["verdict"]=='실패("E_DIFFERENT")'
        assert [row["passed"] for row in right["checks"]]==[True,True,True]
        stmt=session.engine.known[correct-1]["statement"]["id"]
        scoped=make(scope=[(stmt,2)])
        assert scoped.respond({"tool":"list"})["검토가능"]==[correct]
        rejected("E_SCOPE",scoped.respond,act(site("새벽::초기값",1)))
        rejected("E_SCOPE",scoped.respond,act(wrong))
        empty=make(checks=rules[1:])
        assert "상태" in empty.respond({"tool":"list"}) and commands(empty)==initial
        rejected("E_UNAVAILABLE",empty.respond,act(correct))
        assert empty.respond(dict(tool="ask",question="어느 화면을 바꿀까요?"))["question"]
        rejected("E_CLOSED",empty.respond,{"tool":"list"})
        rejected("E_REVISION",Review,EXE,IMAGE,DEMO,"0"*64,rules)
        rejected("E_CASE",make,rules+rules)
        rejected("E_RULE",Check,"첫화면",(),"변경")
        rejected("E_STATE",Observation,"글자","")
        # The four payloads must not compare equal just because the display contains the same word.
        states=w/"states.omni"
        states.write_bytes('1 함수 미확인\n1-1 출력 논리\n1-2 반환 논리.모름\n2 함수 빈값\n2-1 출력 선택<글자>\n2-2 반환 없음\n3 함수 오류값\n3-1 출력 결과<글자,글자>\n3-2 반환 실패("모름")\n4 함수 문구\n4-1 출력 글자\n4-2 반환 "모름"\n'.encode())
        code=w/"states.obc"
        cli("build",states,code)
        observed=observations(cli,code,[Check(n,(),"보존") for n in ("미확인","빈값","오류값","문구")])
        assert len({x["state"] for x in observed})==4
        assert fingerprint(DEMO)==before
        return dict(before=before,modelCalls=0,denials=errors,correct=right,wrong=other,
                    different=mismatch,states=observed,reviewOnly=True,missingGoalStopsPreview=True)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    f=OUT/"review.json"
    if "--record" in sys.argv and not f.exists():f.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf8")
    assert json.loads(f.read_bytes())==doc
    print("PASS",doc["denials"],[r["value"] for r in doc["states"]])
