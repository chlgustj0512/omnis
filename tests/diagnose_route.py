"""Post hoc comparison by the actual observed use of permitted sites.

Reads the answer key only after both arms, all grading decisions and model
usage are sealed. Never used for selection, prompting or marking success.
"""
import sys
import trial_route as t
from trial_route import lines,read,seal,OUT,LOG,PROJECTS,SUITE


def classify():
    projects=read(PROJECTS)["projects"]
    cases=read(SUITE)["cases"]
    scores=read(OUT/"scores.json")["sessions"]
    assert len(scores)==56 and len(read(OUT/"holds.json")["details"])==16
    runs=lines(LOG)
    seen={}
    for r in runs:
        if r["arm"]!="split" or r["group"]!="open":continue
        for step in r["history"]:
            view=step.get("response",{})
            if "문장별예시" not in view:continue
            i=r["project"]
            p,c=projects[i],cases[i]
            lookup={site:loads for ids,_,loads in view["문장별예시"]["행"] for site in ids}
            targets=[]
            for j,allowed in enumerate(c["allow"]):
                if not allowed:continue
                entry=p["entries"][j]
                intended=[n for n,(key,argv,_) in enumerate(view["입력예시"],1)
                          if key==entry and int(argv[0])>0]
                matching=[v for v in view["값목록"] if v["값"]==p["old"] and v["종류"]==p["kind"]]
                valid=[v["site"] for v in matching if v["함수"]==p["modules"][j]+"::"+p["leaf"] and v["순번"] in allowed]
                assert len(valid)==len(allowed) and all(lookup[k]==lookup[valid[0]] for k in valid)
                relevant=lookup[valid[0]]
                assert set(intended)<=set(relevant)
                would_keep=[v["site"] for v in matching if lookup[v["site"]]==intended]
                targets.append(dict(feature=entry,sites=valid,active=intended,loads=relevant,
                   sameTypeAndOld=len(matching),exactLoadMatches=would_keep,
                   lostAll=set(valid).isdisjoint(would_keep),extraSites=sorted(set(would_keep)-set(valid))))
            assert seen.setdefault(i+1,targets)==targets
    details=[]
    for r,s in zip(runs,scores,strict=True):
        if s["group"]!="open":continue
        targets=seen.get(s["case"],[])
        group="unknown" if not targets else "alsoAtZero" if any(x["lostAll"] for x in targets) else "onlyActive"
        desired={k for row in targets for k in row["sites"]}
        proposals=[]
        for step in r["history"]:
            cmd=step["action"]
            if cmd.get("tool")!="edit":continue
            ids=[c["site"] for c in cmd["changes"]]
            proposals.append(dict(sites=ids,accepted="확정가능" in step.get("response",{}),
                 touchesAny=bool(desired.intersection(ids)),touchesOther=bool(set(ids)-desired),
                 coversAll=bool(targets) and all(not set(x["sites"]).isdisjoint(ids) for x in targets)))
        details.append(dict(case=s["case"],seed=s["seed"],arm=s["arm"],stratum=group,
                            ok=s["ok"],stats=s["stats"],proposals=proposals))
    def summarize(rows):
        return dict(sessions=len(rows),success=sum(r["ok"] for r in rows),
            attempted=sum(bool(r["proposals"]) for r in rows),
            anyPermitted=sum(any(p["touchesAny"] for p in r["proposals"]) for r in rows),
            onlyPermittedAndAllTargets=sum(any(p["coversAll"] and not p["touchesOther"]
                    for p in r["proposals"]) for r in rows),
            input=sum(r["stats"]["input"] for r in rows),tools=sum(r["stats"]["tools"] for r in rows))
    groups={k:{a:summarize([r for r in details if r["arm"]==a and (k=="all" or k==r["stratum"])])
               for a in t.ARMS} for k in ("all","onlyActive","alsoAtZero","unknown")}
    flat=[v for cells in seen.values() for v in cells]
    return dict(postHoc=True,knownTasks=len(seen),targets=len(flat),lost=sum(r["lostAll"] for r in flat),
                extra=sum(len(r["extraSites"]) for r in flat),groups=groups,
                mapping={str(k):v for k,v in sorted(seen.items())},details=details)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=classify()
    p=OUT/"sites.json"
    if "--record" in sys.argv and not p.exists():seal(p,result)
    assert read(p)==result
    print(result["targets"],result["lost"],result["groups"])
