"""Verify first exposure, chosen goals, permissions and assigned denominator separately."""
from collections import Counter
import sys,operator
import trial_where as h
from trial_where import OUT,BASE,LOCK,SUITE,LOG,RESPONSES,read,digest,lines,seal
import account_aim

def targets(p,c):
    return {i*2+j+1:str(v).lower() if type(v) is bool else v
            for i,k in enumerate(h.PUBLIC) for j,v in enumerate(c["wanted"])
            if k>=p["minimum"][j] and v!=p["old"]}

def translated(project,action,arm):
    result={}
    compare={"=":operator.eq,"!=":operator.ne,">":operator.gt,">=":operator.ge,"<":operator.lt,"<=":operator.le}
    for goal in action["goals"]:
        if arm=="focus":
            ids=goal["cases"]
        else:
            try:
                bound=int(goal["bound"])
                if str(bound)!=goal["bound"]:return None
            except ValueError:return None
            ids=[2*n+project["entries"].index(goal["entry"])+1 for n,k in enumerate(h.PUBLIC)
                 if compare[goal["op"]](k,bound)]
        if not ids:return None
        for key in ids:
            if key in result:return None
            result[key]=goal["value"]
    return result

def audit():
    with h.environment():
        cfg=h.validate()
        projects=read(h.PROJECTS)["projects"]
        cases=read(SUITE)["cases"]
        scores=account_aim.recount()
        assert scores==read(OUT/"scores.json")
    rows=[]
    calls=iter(lines(RESPONSES))
    for n,(run,s) in enumerate(zip(lines(LOG),scores["sessions"],strict=True)):
        arm=s["arm"];idx=s["case"]-1
        p=projects[idx];c=cases[idx]
        ids=h.public_settings(BASE/str(idx)/"app.ons")
        assert all(b["function"] in ids for trial in run["trials"] for b in trial["bound"])
        got_menu=False
        exact=proposals=0
        now=None
        selected={}
        for j,item in enumerate(run["history"]):
            call=next(calls)
            if j==0:
                assert call["messages"]==[dict(role="system",content=cfg["prompts"][arm]),
                    dict(role="user",content=c["steps"][0]["request"])]
                assert call["schema"]==cfg["initial"]
            for rule in call["schema"]["oneOf"]:
                props=rule["properties"]
                if "goals" not in props:continue
                assert got_menu
                fields=props["goals"]["items"]["properties"]
                if arm=="split":
                    assert set(fields)=={"entry","op","bound","value"}
                    assert fields["entry"]["enum"]==p["entries"]
                else:assert set(fields)=={"cases","value"}
            act=item["action"]
            op=act.get("tool")
            response=item.get("response",{})
            if op=="list" and "위치" in response:
                got_menu=True
                assert sum(r[-1] for r in response["위치"])==2*p["width"]
                assert "계약" in response and len(response["예시"])==len(h.PUBLIC)*2
                assert [(r[1],r[2])for r in response["예시"]]==[(e,[str(k)]) for k in h.PUBLIC for e in p["entries"]]
            if op in ("seek","edit"):
                assert got_menu
                selected={r["candidate"]:op for r in response.get("후보",[])}
            if op=="seek":
                proposals+=1
                translated_goal=translated(p,act,arm)
                if c["group"]!="ask" and translated_goal==targets(p,c):exact+=1
                if "후보" in response:
                    assert translated_goal is not None
                    assert sorted(i for ids0 in response["선택예시"] for i in ids0)==sorted(translated_goal)
                    if response["후보"]:assert dict(response["바뀐예시"])==translated_goal
            if op=="apply" and "revision" in item:now=selected[act["candidate"]]
        assert (now is not None)==(s["status"]=="saved")
        rows.append(dict(case=s["case"],seed=s["seed"],arm=arm,group=s["group"],offered=got_menu,
                         goals=proposals,exact=exact,savedBy=now,ok=s["ok"],first=s["first"],
                         copies=s["attempts"],wrong=s["wrong"],asks=s["asked"]))
    assert next(calls,None) is None
    summary={}
    for g in cfg["groups"]:
        pair=summary[g]={}
        for arm in cfg["arms"]:
            subset=[x for x in rows if x["group"]==g and x["arm"]==arm]
            data=scores["groups"][g]["arms"][arm]
            assert len(subset)==data["count"] and sum(v["ok"]for v in subset)==data["done"]
            pair[arm]=dict(menu=sum(r["offered"]for r in subset),tried=sum(r["goals"]>0 for r in subset),
                first=sum(r["first"]=="seek"for r in subset),goals=sum(r["goals"] for r in subset),
                exact=sum(r["exact"]for r in subset),anyExact=sum(r["exact"]>0 for r in subset),
                copies=sum(r["copies"] for r in subset),viaSeek=sum(r["ok"] and r["savedBy"]=="seek" for r in subset),
                viaEdit=sum(r["ok"] and r["savedBy"]=="edit" for r in subset),scores=data)
    return dict(summary=summary,rows=rows,log=digest(LOG),scores=digest(OUT/"scores.json"))
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    f=OUT/"review.json"
    result=audit()
    if "--record" in sys.argv:seal(f,result)
    assert read(f)==result
    print("PASS",len(result["rows"]))
