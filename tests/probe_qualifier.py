"""Post-trial development only. Rephrase the final turn, no edits, no new held-out claims."""
import sys
from trial_qualifier import run,read,lines,driver,OUT,LOG,LOCK,SUITE,RESPONSES,digest,candidate

DEST=OUT/"probe.json"
RESP=OUT/"probe-replies.jsonl"
NOTE="""원문에 나온 단가를 적용하는 항목만 보세요. 다른 조건은 그대로 두고 각 수량을 두 배로 늘리면 그 항목의 금액도 두 배가 될까요?
'대당', '한 개당', '할 때마다'처럼 단가를 적용하는 수량이면 두 배, '상관없이', '무관하게', '관계없이'의 대상이면 그대로입니다. 분명하지 않으면 모름입니다. 전체 견적의 합계는 묻지 않습니다.
"""


def prompt(turn):
    # Only the model's prior dialogue is visible, exactly as in this conversation.
    prefix=turn["messages"][:-1]
    catalog=run.json.loads(prefix[3]["content"].splitlines()[1])
    x,y=[label.removesuffix("에 비례") for label in catalog["기준"][1:3]]
    assert x!=y
    msg=[*prefix,dict(role="user",content=NOTE+prefix[1]["content"])]
    schema=run.reader.schema(**{k:["두 배","그대로","모름"] for k in (x,y)})
    return msg,schema


def subset():
    assert len(lines(LOG))==36 and read(OUT/"trial.json")["assignments"]==36
    ids={r["project"] for r in lines(LOG) if r["route"]=="scope" and r["group"]=="single"
         and not r["complete"] and r["trace"].get("scopeRetry")}
    assert len(ids)==6
    return [t for t in lines(RESPONSES) if t["project"] in ids and t["route"]=="scope" and t["turn"]==2]


def probe():
    assert not RESP.exists() and not DEST.exists()
    with driver.old.server() as tags:
        assert tags[run.MODEL]==read(LOCK)["hash"]
        for turn in subset():
            msg,schema=prompt(turn)
            reply=driver.captured(msg,driver.SEED,run.MODEL,schema)
            run.append(RESP,dict(project=turn["project"],messages=msg,schema=schema,reply=reply))
            print(turn["project"]+1,reply["answer"],flush=True)


def report():
    data=lines(RESP)
    cases=read(SUITE)["cases"]
    checks=[]
    for turn,item in zip(subset(),data,strict=True):
        i=turn["project"]
        msg,schema=prompt(turn)
        assert item["project"]==i and item["messages"]==msg and item["schema"]==schema
        reply=item["reply"]
        sent=driver.payload(run.MODEL,schema,msg)
        assert reply["requestHash"]==run.sha256(sent).hexdigest() and reply["requestBytes"]==len(sent)
        answer=candidate.decode(reply["answer"],schema["properties"])
        values=[answer[k] for k in schema["required"]] if answer else []
        criterion={("두 배","그대로"):1,("그대로","두 배"):2,("두 배","두 배"):3,("그대로","그대로"):0}.get(tuple(values))
        expected=cases[i]["steps"][0]["index"]
        checks.append(dict(project=i,choice=criterion,expected=expected,ok=criterion==expected))
    return dict(developmentOnly=True,trial=digest(LOG),replies=digest(RESP),saves=0,
                matched=sum(r["ok"] for r in checks),cases=checks,
                totals={k:round(sum(t["reply"][k] for t in data),3) for k in ("input","output","ms","requestBytes")})


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--live" in sys.argv:
        probe()
        driver.sealed(DEST,report())
    assert read(DEST)==report()
    print(report())
