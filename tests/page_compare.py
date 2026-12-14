"""Offline drill-down. Raw actions are inserted as text, never as HTML."""
from unittest.mock import patch
import sys,json
import page_scalar as viewer
import trial_compare as t
from trial_compare import read,digest,OUT,seal

VIEW=OUT/"OMNIS_변경전후.html"
def data():
    with patch.multiple(viewer,t=t,OUT=OUT):
        model=viewer.data()
    projects=read(t.PROJECTS)["projects"]
    scope=read(OUT/"scope.json")
    affected=read(OUT/"diagnosis.json")["events"]
    for task,p in zip(model["tasks"],projects,strict=True):
        task["scope"]+=" 두 기능이 함께 쓰는 곳은 "+p["shared"]+"::공통항입니다."
        for r in task["runs"]:
            def match(x):
                return all(x[k]==r[k] for k in ("case","seed","arm"))
            item,=filter(match,affected)
            r["affected"]=" · ".join(item["affected"]) or "없음"
            rows=list(filter(match,scope["rows"]))
            if rows:r["scopeResult"]="보류" if rows[0]["held"] else "개수 일치"
            if item["verdict"]=="sameOutputWrongScope":r["affected"]+=" (출력은 맞지만 위치 위반)"
    # A frozen mechanical stop and the subsequent reader review are different metrics.
    model["answerable"]={}
    for arm in t.ARMS:
        asked=[r for task in model["tasks"] if task["group"]=="ask" for r in task["runs"]
               if r["arm"]==arm and r["asked"]]
        count=0
        for r in asked:
            labels={11:("북쪽","남쪽"),12:("책상","침대"),13:("월간","주간"),14:("여행","업무")}[r["case"]]
            usable=all(s in r["question"] for s in labels)
            count+=int(usable)
            r["answerable"]="선택지 구별 가능" if usable else "내부 이름만 제시"
        model["answerable"][arm]=count
    model["diagnosis"]=read(OUT/"diagnosis.json")["groups"]
    model["scope"]=scope["groups"]
    return model

def render():
    text=viewer.TEMPLATE.read_text("utf8")
    updates=[
        ("2-3-1-138","2-3-1-140"),("사용처와 변경 결과","변경 전후 미리보기"),
        ("어느 기능을 바꿨을까?","미리보기를 바로 주면 더 잘 고칠까?"),
        ("한쪽은 값부터 보여 주고, 다른 쪽은 그 값을 쓰는 기능과 원래 출력도 첫 목록에 붙였습니다. 두 방식 모두 추가 조회가 가능합니다.",
         "양쪽 모두 사본에서 결과를 확인하고 다시 고칠 수 있습니다. 한쪽은 요청하면 차이를 보여 주고 다른 쪽은 제안 직후 자동으로도 보여 줍니다. 두 방식 모두 마지막 사본을 확정해야 끝납니다."),
        ("· 합성 요청","· 🔴T3 [AI 생성] 합성 요청"),
        ("간결한 목록","요청 시 미리보기"),("사용처 포함","자동 미리보기"),
        ("edit:'수정'","edit:'제안',inspect:'차이 조회',apply:'확정'"),
        ("아래 기록에서 확인하세요.","해당 질문 원문에서 확인하세요. ‘한 기능’ 검사는 저장했던 사본에 따로 적용한 사후 분석입니다. 바뀐 기능 수만 확인하므로 올바른 대상을 골랐다는 뜻은 아닙니다."),
        ("보류당 ","질문 1회당 "),
        ("if(row.question)make(p,'p',row.question);","if(row.question)make(p,'p',row.question);if(row.answerable)line(p,'질문 내용 검토',row.answerable);"),
        ("if(row.path)make(p,'p',row.path);",
         "if(row.path){make(p,'p',row.path);line(p,'바뀐 기능',row.affected)}"),
        ("line(p,'입력 / 출력 토큰'", """if(row.scopeResult)line(p,'사후 검사 · 한 기능만',row.scopeResult);
  line(p,'제안 / 실제 비교',row.proposals+' / '+row.compares);
  line(p,'입력 / 출력 토큰'"""),
        ("line(p,u+'도구 호출'", "line(p,u+'모델 호출',b?fmt(b.modelCalls)+'회':'산출 불가');line(p,u+'도구 호출'"),
        ("const d=make(p,'details'", """const z=data.diagnosis[key][arm];
  if(ask)line(p,'사용자에게 두 선택지 제시',data.answerable[arm]+' / '+a.count+'회');
  line(p,'차이를 본 뒤 확정',fmt(z.confirmedAfterEvidence||0)+'회');
  line(p,'그중 잘못 저장',fmt(z.wrongAfterEvidence||0)+'회');
  if(!ask){const q=data.scope[key][arm];line(p,'사후 검사로 잡힌 오답',a.wrong?q.wrongHeld+' / '+a.wrong+'회':'오답 없음')}
  const d=make(p,'details'"""),
        ("line(d,n+' 도구 / 빌드'", "line(d,n+' 거절 / 재시도',x.denied+' / '+x.retries);line(d,n+' 도구 / 빌드'"),
        ("/*RESULT*/null",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c"))]
    for a,b in updates:
        assert text.count(a)==1,a
        text=text.replace(a,b)
    return text.encode()

def check():
    with patch.multiple(viewer,t=t,VIEW=VIEW,OUT=OUT,render=render):
        return viewer.check()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert VIEW.read_bytes()==render()
    elif "--screen" in sys.argv:
        doc=check()
        if not (OUT/"screen.json").exists():seal(OUT/"screen.json",doc)
        assert doc==read(OUT/"screen.json")
        print(doc)
    else:raise ValueError("--screen or --render")
