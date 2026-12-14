"""Two recommendations, identical capabilities. The model never sees grading metadata."""
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch
import json
import judge_public as prior
from test_aim import LIB,WITNESS,AimReview
from public_review import parse,Reject

PUBLIC=prior.PUBLIC
CHECK=(*PUBLIC,-1,8,2,4)
TURNS=5
PROMPT="""사용자가 부탁한 옴니스 프로젝트를 편집해. 응답 5번, 매번 JSON 도구 1개. list로 먼저 공개 예시와 위치를 찾고 필요하면 source로 원문을 봐. 적용 대상이 모호하면 ask의 question으로 대상 이름을 들어 물어봐.
첫 제안은 {start}부터 시도해. 두 방법 모두 가능하고 합쳐서 2번까지야.
seek의 goals 배열에는 바꿀 공개 예시 번호 목록 cases와 바뀐 결과 문자열 value를 적어. 해당 기능의 조건에 맞는 예시를 모두 골라. 나머지 결과는 유지돼.
edit의 changes 배열에는 위치 번호 site와 문자열 old, new를 적어. 예시 case와 위치 site는 다른 번호야. 두 방법 모두 글자는 내용 그대로, 정수는 십진수, 판정은 true 또는 false를 문자열로 써.
목표와 변경 범위에 맞는 후보 하나를 확인한 뒤 apply의 candidate에 후보 번호를 넣어 확정해야 완료야. 고칠 위치를 지정받았다면 반드시 지켜. 여러 후보가 맞으면 하나만 골라."""

def prompt(arm):
    return PROMPT.format(start={"focus":"edit","split":"seek"}[arm])

def outputs(p,values):
    def render(value,quoted):
        if p["kind"]=="boolean":
            assert type(value) is bool
            return "참" if value else "거짓"
        if p["kind"]=="text" and quoted:return json.dumps(value,ensure_ascii=False)
        return value
    def value_at(j,k):
        return values[j] if k>=p["minimum"][j] else p["old"]
    return ["["+", ".join(render(value_at(j,1),True) for j in range(2))+"]",
            *[render(value_at(j,k),False) for k in CHECK for j in range(2)]]

def grade(s,dest,p,c):
    with patch.multiple(prior,CHECK=CHECK,outputs=outputs):
        return prior.grade(s,dest,p,c)

def stats(tok,history,commands,ms):
    actions=[x["action"].get("tool") for x in history]
    proposals=sum(op in ("seek","edit") for op in actions)
    return dict(**tok,ms=ms,tools=len(history),modelCalls=len(history),native=len(commands),
        lookups=sum(op in ("source","list") for op in actions),edits=proposals,retries=max(proposals-1,0),
        denied=sum("error" in step.get("response",{}) or step.get("response",{}).get("후보")==[] for step in history),
        builds=commands.count("build")+commands.count("run-examples")+2*commands.count("compare-examples"))

def interact(exe,project,home,revision,sha,request,arm,fetch):
    editor=AimReview(exe,LIB,WITNESS,project/"app.ons",revision,project/"public.examples",sha,home)
    history=[]
    messages=[dict(role="system",content=prompt(arm)),dict(role="user",content=request)]
    tok={"input":0,"output":0}
    status="limit"
    for j in range(TURNS):
        schema=editor.schema()
        reply=fetch(messages,schema,j)
        for k in tok:tok[k]+=reply[k]
        action=parse(reply["answer"],schema)
        step=dict(action=action)
        history.append(step)
        try:answer=editor.act(action)
        except Reject as err:answer=dict(error=str(err))
        if editor.closed:
            status="saved" if editor.engine.saved else "ask"
            step.update(answer)
            break
        step["response"]=answer
        messages.extend([dict(role="assistant",content=reply["answer"]),
            dict(role="user",content=json.dumps(answer,ensure_ascii=False,separators=(",",":")))])
    return editor,history,status,tok

def execute(exe,project,home,p,c,arm,fetch):
    start=perf_counter_ns()
    editor,h,status,tok=interact(exe,project,home,p["revision"],p["files"]["public.examples"],
                            c["steps"][0]["request"],arm,fetch)
    s=editor.engine
    assert s.saved==editor.destination.exists()==(status=="saved")
    if s.saved:
        verdict=grade(s,editor.destination,p,c)
    else:
        verdict=dict(saved=False,asked=status=="ask",scope=False,behavior=False,complete=False)
        if status=="ask":verdict["question"]=h[-1]["action"]["question"]
    s.current()
    elapsed=round((perf_counter_ns()-start)/1e6,3)
    return dict(group=c["group"],arm=arm,status=status,history=h,
        stats=stats(tok,h,s.calls,elapsed),verdict=verdict,commands=s.calls,
        trials=editor.native,audits=editor.audit)
