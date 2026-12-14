"""Read-only audit. Pair every observed offer and subsequent decision across the two readers."""
from collections import Counter
from unittest.mock import patch
import sys
import verify_separate as audit
import trial_clauses as t


def inspect():
    data=t.read(t.OUT/"accounting.json")
    with patch.object(audit,"t",t):
        groups=audit.audit(data)
    rows=t.lines(t.LOG)
    cases=t.read(t.SUITE)["cases"]
    projects=t.read(t.PROJECTS)["projects"]
    classifications=[]
    summary={}
    for row,s in zip(rows,data["sessions"],strict=True):
        i,arm=row["project"],row["arm"]
        p,c=projects[i],cases[i]
        text=c["steps"][0]["request"]
        roles=["앱::"+name for name in p["roles"]]
        offers=[step["result"] for step in row["turns"] if (step["action"] or {}).get("tool")=="list"]
        suggested=[x["편집후보"] for x in offers if "편집후보" in x]
        if c["group"]=="ask":
            state="question" if s["ok"] else "wrongSave" if s["wrong"] else "unresolved"
        elif s["ok"]:
            state="complete"
        elif s["wrong"]:
            state="wrongSave"
        elif not offers:
            state="noLookup"
        elif not suggested:
            state="noOffer"
        else:
            state="afterOffer"
        expected={p["names"][c["side"]]+"::"+p["branches"][c["side"]][j][0] for j in c["allow"]}
        exact=bool(suggested) and all({r["함수"] for r in offer}==expected for offer in suggested)
        key=c["group"]+"/"+arm
        counts=summary.setdefault(key,Counter())
        counts[state]+=1
        if suggested and not exact:
            counts["unsafeOffer"]+=1
        diag={}
        if c["group"]=="open":
            roles.sort()
            fn=t.phrases.resolve if arm=="split" else t.prior.focus.resolve
            found=fn(text,roles,[])
            diag["role"]=found[0] if found else None
            if not found and arm=="split":
                stop=t.phrases.STOP.search(text)
                diag["stop"]=stop[0] if stop else None
            if suggested:
                assert found and all(x["변경"]==found[0] for x in offers if "편집후보" in x)
        classifications.append(dict(case=i+1,arm=arm,seed=row["seed"],reason=c["reason"],outcome=state,offered=bool(suggested),exact=exact,diagnostic=diag))
    return dict(groups=groups,summary=summary,sessions=classifications,log=t.digest(t.LOG))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    info=inspect()
    file=t.OUT/"analysis.json"
    if "--record" in sys.argv:
        t.seal(file,info)
    assert info==t.read(file)
    print(info["summary"])
