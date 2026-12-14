"""Lookup first. Same program editor and independent grader as the optional-lookup run."""
from run_spans import t
from trial_spans import *

PROMPT="""사용자가 원하는 수정에 해당하는 사용처와 계산 기준을 프로젝트에서 찾으세요.
먼저 도구로 전체 프로젝트의 사용처 또는 호출 관계를 조회하세요. 둘 다 같은 연결과 수량 두 가지를 보여 줍니다.
조회 후에는 알맞은 사용처 이름 하나와 기준 하나를 답하세요. 요청에서 단가가 붙는 이름을 기준으로 고르세요. 두 수량 모두에 비례하면 곱을 고르세요. 사용처 또는 기준이 불분명하면 해당 항목에 모름을 답하세요."""
FIRST=schema(조회=["사용처","호출관계"])
def choose(q,p,invoke,turn):
    messages=[dict(role="system",content=PROMPT),dict(role="user",content=q)]
    def ask(s):
        answer=turn(messages,s)
        messages.append(dict(role="assistant",content=answer))
        try:r=json.loads(answer,object_pairs_hook=ph.core.unique)
        except (ValueError,TypeError):return {}
        if type(r)!=dict or set(r)!=set(s["properties"]) or any(v not in s["properties"][k]["enum"] for k,v in r.items()):
            return {}
        return r
    action=ask(FIRST)
    if not action:return ph.core.hold("shape")
    listing=invoke("literals",*ph.core.flags(p),"--context",1,128)
    meta=read(p/"goals.json");index=ph.core.discover(meta,listing)
    if action["조회"]=="사용처":
        pairs={"사용처별 함수":index}
    else:
        pairs={"호출관계":[dict(함수=f,사용처=k)for k,v in index.items()for f in v]}
    x,y=meta["axes"]
    rules=["한 번만",x+"에 비례",y+"에 비례",x+"과 "+y+"의 곱에 비례"]
    catalog=dict(**pairs,기준=rules)
    messages.append(dict(role="user",content="도구 결과\n"+wire(catalog)+"\n원래 요청에 맞는 사용처와 기준을 선택하세요."))
    r=ask(schema(사용처=[*index,"모름"],기준=rules+["모름"]))
    if not r:return ph.core.hold("shape")
    if r["사용처"]=="모름":return ph.core.ask("ask-target")
    if r["기준"]=="모름":return ph.core.ask("ask-basis")
    return dict(status="chosen",role=r["사용처"],rule=rules.index(r["기준"])+1)

def pilot():
    with driver.old.server() as tags:
        assert tags[MODEL]==read(LOCK)["hash"]
        for i in (0,2,9):
            q=read(SUITE)["cases"][i]["steps"][0]["request"]
            def turn(msg,s):
                reply=driver.captured(msg,driver.SEED,MODEL,s)["answer"]
                print(reply,flush=True)
                return reply
            def invoke(*args):return decode(call(*map(str,args),exe=EXE))
            print(choose(q,BASE/str(i),invoke,turn))
if __name__=="__main__":pilot()
