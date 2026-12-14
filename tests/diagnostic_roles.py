"""Post-trial evidence only. Recover native diagnostics discarded by the model adapter.
Run the identical proposal, never save, infer or substitute the target or replacement."""
from collections import Counter
import re,sys,subprocess,json
import trial_roles as t
from trial_roles import OUT,EXE,read,lines,seal,digest

def recover():
    records=[]
    projects=read(t.PROJECTS)["projects"]
    logs=lines(t.LOG)
    assert len(logs)==56
    cache={}
    for row in logs:
        i=row["project"]
        folder=t.BASE/str(i)
        package=folder/"app.ons"
        project=projects[i]
        assert digest(package)==project["files"]["app.ons"]
        for j,step in enumerate(row["history"]):
            if step.get("response",{}).get("error")!="E_PATCH":continue
            assert step["action"]["tool"]=="edit"
            if i not in cache:
                raw=t.cli("value-sites",package,project["revision"],"--uses")
                cache[i]=json.loads(raw)["sites"]
            params=[]
            for change in step["action"]["changes"]:
                site=cache[i][change["site"]-1]
                params.extend([site["statement"]["id"],str(site["at"]),site["kind"],change["old"],change["new"]])
            p=subprocess.run([EXE,"plan-value",package,project["revision"],*params],capture_output=True,timeout=30)
            assert p.returncode==2 and not p.stdout
            match=re.search(r" E_PATCH: (.+?) \[id=([0-9a-f-]{36})\]$",p.stderr.decode().strip())
            assert match and match[2] in params[::5],p.stderr.decode()
            records.append(dict(case=i+1,seed=row["seed"],arm=row["arm"],group=row["group"],
                turn=j+1,message=match[1],statement=match[2],sameOnRetry=any(
                    x["action"]==step["action"] for x in row["history"][:j])))
        assert digest(package)==project["files"]["app.ons"]
    summary={}
    for group in ("open","located","ask"):
        summary[group]={}
        for arm in t.ARMS:
            selected=[x for x in records if x["group"]==group and x["arm"]==arm]
            summary[group][arm]=dict(reasons=dict(Counter(x["message"] for x in selected)),
                repeated=sum(x["sameOnRetry"] for x in selected))
    return dict(groups=summary,records=records,modelCalls=0,edits=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=recover()
    dest=OUT/"diagnostics.json"
    if "--record" in sys.argv and not dest.exists():seal(dest,doc)
    assert doc==read(dest)
    print(doc["groups"])
