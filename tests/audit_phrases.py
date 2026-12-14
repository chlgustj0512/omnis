"""Independent scoring from request intent, response bytes, changed positions and observations."""
from trial_phrases import *

def audit():
    aggregate=report()
    assert aggregate==read(OUT/"trial.json")
    cases=read(SUITE)["cases"];projects=read(PROJECTS)["projects"]
    logs=lines(LOG)
    turns={t["identity"]:t for t in lines(RESPONSES)}
    proof={}
    ids={(r["project"],r["step"],r["route"]):r for r in logs}
    results={}
    for r in logs:
        i,k,a=r["project"],r["step"],r["route"]
        c=projects[i];case=cases[i];job=case["steps"][k-1]
        label=(r["group"],a)
        count=results.setdefault(label,Counter())
        count["requests"]+=1
        count["calls"]+=len(r["calls"])
        if r["modelCalls"]:
            msg=turns[r["identity"]]["reply"]
            count["input"]+=msg["input"];count["output"]+=msg["output"]
            count["modelCalls"]+=1
            if r["saved"]:
                quote=ph.decode(msg["answer"])
                assert r["proof"]["quote"]==quote
                assert all(v and v in job["request"] for v in quote)
        if r["group"]=="ask":
            assert not r["saved"] and not r["complete"]
            assert r["answered"]==(r["status"]=="ask" and r["reason"]==job["question"])
            continue
        if a.endswith("/fallback") and k==1:
            existing=ids[i,k,"original"]
            assert r["modelCalls"]==int(existing["status"]=="ask")
            if existing["complete"]:
                assert r["complete"] and existing["files"]==r["files"]
        if not r["saved"]:
            assert not r["complete"]
            continue
        review=r["review"];edit,=review["plan"]["changes"]
        assert r["files"]["program.obc"]==review["plan"]["imageSha256"]
        assert r["files"]["omnis.lock"]==review["plan"]["nextLockSha256"]
        assert r["files"]["program.omni"]==c["files"]["program.omni"]
        assert r["files"]["goals.json"]==c["files"]["goals.json"]
        assert all(r["files"][("app" if t["package"]=="app" else t["package"])+".units"]==t["after"] for t in review["tables"])
        assert all(r["files"][pkg["packageId"]+".ons"] for pkg in review["plan"]["packages"])
        positions=[j for j in c["order"] for _ in range(3 if c["equal"]==j else 1)]
        index=positions[edit["position"]-1]
        authorized=(edit["alias"]==c["names"][job["side"]] and edit["function"]==c["func"] and
                    index==job["index"] and edit["old"]==str(job["old"]) and edit["new"]==str(job["new"]))
        values=[]
        for side in range(2):
            for x,y in INPUTS:
                cs=[c["amount"]]*4
                for change in case["steps"][:k]:
                    if change["side"]==side:
                        cs[change["index"]]=change["new"]
                val=cs[0]+x*cs[1]+y*cs[2]+x*y*cs[3]
                val+=int(c["shared"])*c["amount"]+7*int(c["shape"]=="tier" and x>0)
                values.append(val)
        correct=authorized and values==r["observed"]
        assert correct==r["complete"]
        if correct:
            count["success"]+=1
            assert r["rule"]==job["index"]+1
            fingerprint=proof.setdefault((i,k),r["files"])
            assert fingerprint==r["files"]
    for (group,a),c in results.items():
        s=aggregate["summary"][group][a]
        assert s["tasks"]==c["requests"] and s["success"]==c["success"]
        for x,y in (("calls","calls"),("input","inputTokens"),("output","outputTokens"),("modelCalls","modelCalls")):
            assert c[x]==s["totals"][y]
    clean=[r for r in logs if r["group"]=="single"]
    common=set.intersection(*[{r["project"] for r in clean if r["route"]==a and r["complete"]}for a in ROUTES])
    return dict(episodes=len(logs),answers=len(turns),saved=sum(r["saved"] for r in logs),
                correct=sum(c["success"]for c in results.values()),uniqueOutputs=len(proof),
                common=sorted(common),rejectedByCategory=dict(Counter(r.get("reason") or r["status"] for r in clean if not r["complete"])),
                loading=lines(BASE/"loads.jsonl"))
if __name__=="__main__":
    assert __debug__
    driver.sealed(OUT/"audit.json",audit());print(read(OUT/"audit.json"))
