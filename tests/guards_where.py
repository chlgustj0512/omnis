"""Post-hoc diagnosis. No edits, candidate selection or grading changes."""
import sys
from count_where import translated,targets
from trial_where import OUT,LOG,SUITE,PROJECTS,read,lines,digest,seal

FILE=OUT/"unchanged.json"
def check():
    projects=read(PROJECTS)["projects"];cases=read(SUITE)["cases"]
    report=[]
    for r in lines(LOG):
        if r["group"]=="ask":continue
        idx=r["project"];p=projects[idx];c=cases[idx];arm=r["arm"]
        menu=None
        for turn,step in enumerate(r["history"]):
            reply=step.get("response",{})
            if "예시" in reply:
                menu={row[0]:row[-1] for row in reply["예시"]}
            op=step["action"]
            if op.get("tool")!="seek" or reply.get("error")!="E_UNCHANGED":continue
            assert menu
            proposed=translated(p,op,arm)
            change,keep=[],[]
            if proposed is not None:
                assert proposed.keys()<=menu.keys()
                for k,v in proposed.items():
                    (keep if v==menu[k] else change).append([k,v])
            report.append(dict(case=idx+1,arm=arm,group=r["group"],seed=r["seed"],turn=turn+1,
                validSelection=proposed is not None,change=change,keep=keep,
                matchesAfterSeparating=bool(change and keep and dict(change)==targets(p,c))))
    summary={}
    for g in ("open","located"):
        for a in ("focus","split"):
            subset=[x for x in report if (x["group"],x["arm"])==(g,a)]
            matched=[r for r in subset if r["matchesAfterSeparating"]]
            summary.setdefault(g,{})[a]=dict(denied=len(subset),matching=len(matched),
                sessions=len({(r["case"],r["seed"])for r in matched}),tasks=sorted({r["case"]for r in matched}))
    return dict(log=digest(LOG),postHoc=True,modelCalls=0,graded=False,summary=summary,attempts=report)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check()
    if "--record" in sys.argv:seal(FILE,data)
    assert read(FILE)==data
    print(data["summary"])
