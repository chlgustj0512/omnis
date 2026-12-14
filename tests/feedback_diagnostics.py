"""Post-trial evidence only. Compare the model trace with both old and new native verdicts.
Run the identical proposal, never save, infer or substitute the target or replacement."""
from collections import Counter
import re,sys,subprocess,json
import trial_diagnostics as t
from trial_diagnostics import OUT,EXE,read,lines,seal,digest

TERMS={11:("북쪽","남쪽"),12:("낱말","숫자"),13:("중앙","역앞"),14:("배드민턴","테니스")}

def named(row):
    return row["verdict"]["asked"] and all(word in "".join(row["verdict"]["question"].split())
        for word in TERMS[row["project"]+1])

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
            native=subprocess.run([EXE,"diagnose-value",package,project["revision"],*params],capture_output=True,timeout=30)
            assert native.returncode==2 and not native.stderr
            doc=json.loads(native.stdout)
            assert doc["code"]=="E_PATCH" and doc["message"]==match[1] and doc["id"]==match[2]
            assert doc["packageId"]==read(package)["packageId"] and doc["revision"]==project["revision"]
            slot=doc["item"]-1
            assert 0<=slot<len(params)//5 and [doc["id"],str(doc["at"]),doc["kind"]]==params[slot*5:slot*5+3]
            detail="이유" in step["response"]
            assert detail==(row["arm"]=="split" and doc["reason"] in t.adapter.HINTS)
            if detail:
                assert doc["item"]==step["response"]["항목"] and doc["field"]==step["response"]["필드"]
                assert doc["reason"]==step["response"]["이유"]
            else:assert step["response"]=={"error":"E_PATCH"}
            hist=row["history"]
            delivered=j+1<len(hist)
            eligible=j+3<=t.api.TURNS and sum(x["action"].get("tool")=="edit" for x in hist[:j+1])<t.api.EDITS
            retried=any(x["action"].get("tool")=="edit" for x in hist[j+1:])
            preview=any("바뀜" in x.get("response",{}) for x in hist[j+1:])
            records.append(dict(detail=detail,reason=doc["reason"],field=doc["field"],item=doc["item"],
                delivered=delivered,eligible=eligible,retried=retried,laterPreview=preview,
                laterSuccess=row["verdict"]["complete"],case=i+1,seed=row["seed"],arm=row["arm"],group=row["group"],
                turn=j+1,message=match[1],statement=match[2],sameOnRetry=any(
                    x["action"]==step["action"] for x in row["history"][:j])))
        assert digest(package)==project["files"]["app.ons"]
    summary={}
    for group in ("open","located","ask"):
        summary[group]={}
        for arm in t.ARMS:
            selected=[x for x in records if x["group"]==group and x["arm"]==arm]
            summary[group][arm]=dict(reasons=dict(Counter(x["message"] for x in selected)),
                repeated=sum(x["sameOnRetry"] for x in selected),
                sessions=len({(x["case"],x["seed"]) for x in selected}),
                events=len(selected),seenDetail=sum(x["detail"] and x["delivered"] for x in selected),
                namesBoth=sum(named(x) for x in logs if x["group"]=="ask" and x["arm"]==arm) if group=="ask" else None,
                **{key:sum(x[key] for x in selected) for key in ["detail","delivered","eligible","retried","laterPreview","laterSuccess"]})
    return dict(groups=summary,records=records,modelCalls=0,edits=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=recover()
    dest=OUT/"diagnostics.json"
    if "--record" in sys.argv and not dest.exists():seal(dest,doc)
    assert doc==read(dest)
    print(doc["groups"])
