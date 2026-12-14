"""Build a read-only explanation of each user request from saved evidence.
No transcript-derived suggestion feeds back into the experiment.
"""
from collections import Counter
from trial_approval import OUT,ARMS,SEEDS,LOG,SUITE,PROJECTS,read,lines,digest,seal,guard
import sys


def action_label(turn):
    a=turn["action"]
    out=turn["result"]
    if not a: return "형식 오류"
    op=a["tool"]
    if op=="list":
        if isinstance(out,dict) and "편집후보" in out:
            return f'후보 {len(out["편집후보"])}개 조회'
        return "목록 조회"
    if op=="source": return "원문 조회"
    if op=="ask": return "질문 선택"
    if op=="edit":
        label=f'{a["target"]}의 {a["at"]}번 값 {a["old"]} → {a["new"]}'
        if turn["event"]=="편집거절":
            return label+" · 거절 ("+str(out.get("error","형식 확인"))+")"
        return label
    return op


def status(r):
    v=r["verdict"]
    if r["initialQuestion"]: return "모델 호출 전 질문"
    if v["complete"]: return "변경 완료"
    if v["saved"]:
        if r["group"]=="ask": return "보류해야 했으나 저장"
        if not v["scope"]: return "허용 범위 밖 저장"
        return "동작 불일치"
    if v["asked"]: return "질문으로 종료"
    return "저장 없이 미완료"


def build():
    cfg=read(SUITE)
    projects=read(PROJECTS)["projects"]
    account=read(OUT/"accounting.json")
    rows=lines(LOG)
    assert digest(LOG)==account["log"]
    lookup={(r["case"],r["seed"],r["arm"]):r for r in account["sessions"]}
    assert len(lookup)==len(rows)==128
    result={}
    for j,row in enumerate(rows):
        i=row["project"]
        key=i+1,row["seed"],row["arm"]
        assert key not in result
        target=lookup[key]
        assert target["order"]==j and target["status"]==row["status"]
        v=row["verdict"]
        correct=v["asked"] and not v["saved"] if row["group"]=="ask" else v["complete"]
        assert correct==target["ok"]
        actions=[action_label(turn) for turn in row["turns"]]
        question=row["initialQuestion"]
        assert not question or (row["arm"]=="split" and not actions and question==guard.QUESTION)
        assert len(actions)==row["stats"]["tools"]
        observed=None
        if v["saved"]:
            p=projects[i%16]
            side,idx,num=v["actual"]
            observed=dict(role=p["roles"][side],path=p["names"][side]+"::"+p["branches"][side][idx][0],
                          old=p["old"],new=num,scope=v["scope"],behavior=v["behavior"])
        sources=[]
        for turn in row["turns"]:
            out=turn["result"]
            if isinstance(out,dict) and "편집후보" in out:
                for opt in out["편집후보"]:
                    sources.append((opt["target"],opt["함수"],opt["values"]))
        first=row["turns"][0]["reply"]["requestHash"] if actions else None
        result[key]=dict(seed=row["seed"],arm=row["arm"],status=status(row),ok=correct,
                         stats=row["stats"],actions=actions,asked=question,observed=observed,
                         first=first,seen=[list(s) for s in sources])
    detail=[]
    for i,c in enumerate(cfg["cases"]):
        pairs=[]
        for seed in SEEDS:
            x,y=[result[i+1,seed,arm] for arm in ARMS]
            assert x["first"] and (y["asked"] or y["first"]==x["first"])
            if y["asked"]: mode="early"
            elif x["ok"]!=y["ok"]: mode="diverged"
            else: mode="same"
            pairs.append(dict(seed=seed,mode=mode,rows=[x,y]))
        detail.append(dict(case=i+1,group=c["group"],request=c["steps"][0]["request"],pairs=pairs))
    byGroup={}
    for group in ("open","located","ask"):
        grouped=[p for c in detail if c["group"]==group for p in c["pairs"]]
        modes=Counter(p["mode"] for p in grouped)
        assert sum(modes.values())==account["groups"][group]["focus"]["count"]
        exact=modified=0
        for p in grouped:
            x,y=p["rows"]
            difference=int(y["ok"])-int(x["ok"])
            if p["mode"]=="early": modified+=difference
            else: exact+=difference
        assert exact+modified==account["groups"][group]["split"]["done"]-account["groups"][group]["focus"]["done"]
        byGroup[group]=dict(counts=dict(modes),deltaBeforeModel=modified,deltaSameFirstRequest=exact)
    return dict(suite=digest(SUITE),log=digest(LOG),groups=byGroup,tasks=detail)


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    path=OUT/"trace.json"
    data=build()
    if "--record" in sys.argv: seal(path,data)
    assert read(path)==data
    print(data["groups"])
