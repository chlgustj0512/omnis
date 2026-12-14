"""Recount the complete task costs and compare actual requests by turn."""
from pathlib import Path
import re
import sys
from unittest.mock import patch

import trial_names as trial
from trial_names import (run, score, ROOT, BASE, OUT, LOCK, SUITE, LOG, PROJECTS, RESPONSES,
                               read, lines, digest, driver, previous)
import algebra_quote
import reverse_qualifier as reverse
import projects_names as projects
import page_names as page
from verify_portable import hashes
import verify_independent as prior

DOC=ROOT/"docs/implementation/AI-EDIT-115.md"
VER=OUT/"verification.json"


def observations():
    with patch.multiple(reverse,BASE=BASE,LOG=LOG,PROJECTS=PROJECTS,SUITE=SUITE,LOCK=LOCK,lib=projects.lib):
        return reverse.report()


def compare_turns(turns, tasks):
    result=[]
    for i,case in enumerate(tasks):
        left,right=([t for t in turns if t["route"]==arm and t["project"]==i] for arm in trial.ARMS)
        for h in (left,right):
            assert [t["turn"] for t in h]==list(range(len(h)))
            assert all(t["suite"]==digest(SUITE) for t in h)
        same=all([t["reply"][key] for t in left[:2]]==[t["reply"][key] for t in right[:2]]
                 for key in ("requestHash","answer"))
        pair=dict(index=i,group=case["group"],samePrefix=same,lengths=[len(left),len(right)])
        if len(left)==len(right)==3 and same:
            a,b=left[2],right[2]
            assert a["schema"]==b["schema"]
            before=a["messages"]
            assert len(before)==6 and before[4]==dict(role="assistant",content=left[1]["reply"]["answer"])
            assert b["messages"]==before
            pair.update(sameRetryPrompt=True,changedAnswer=a["reply"]["answer"]!=b["reply"]["answer"],
                        answers=[t["reply"]["answer"] for t in (a,b)],
                        delta={key:b["reply"][key]-a["reply"][key] for key in ("input","output","requestBytes")})
        result.append(pair)
    return result


def accounting():
    with patch.multiple(prior,trial=trial,BASE=BASE,SUITE=SUITE,LOG=LOG,PROJECTS=PROJECTS,OUT=OUT,
                        RESPONSES=RESPONSES,compare_turns=compare_turns):
        result=prior.accounting()
    del result["matched"]
    projects=read(PROJECTS)["projects"]
    jobs=read(SUITE)["cases"]
    rows=lines(LOG)
    groups={"name":[],"suffix":[],"plain":[]}
    for i,job in enumerate(jobs):
        if job["group"]!="single":
            continue
        req=job["steps"][0]
        label=projects[i]["roles"][req["side"]].removesuffix("견적")
        first=req["request"].split()[0]
        category="name" if label.endswith("쪽") else "suffix" if first.endswith("쪽은") else "plain"
        assert first.startswith(label)
        groups[category].append(i)
    assert [len(g) for g in groups.values()]==[6,3,3]
    result["byName"]={}
    for label,ids in groups.items():
        result["byName"][label]=dict(projects=ids,arms={k:score.costs(
            [r for r in rows if r["route"]==k and r["project"] in ids],projects) for k in trial.ARMS})
    return result


def controls():
    data=read(OUT/"control.json")
    assert data["source"]==digest(RESPONSES) and data["trial"]==digest(LOG)
    rows=lines(LOG)
    assert [p["project"] for p in data["records"]]==list(range(18))
    for p in data["records"]:
        a,b=[next(r for r in rows if r["project"]==p["project"] and r["route"]==k) for k in trial.ARMS]
        assert p["group"]==a["group"]==b["group"] and p["first"]==a["trace"]["first"]
        assert p["original"]["done"]==a["complete"] and p["original"]["saved"]==a["saved"]
        c=p["candidate"]
        if c["status"]=="needs-third":
            assert not a["retries"]
        else:
            assert c["saved"]==c["done"]
            if p["group"]=="ask":
                assert not c["saved"]
    if "--replay" in sys.argv:
        trial.main("--recontrol")


def verify():
    assert digest(LOCK)=="c1763705893f4dae4b225202fd27e6ce7428baed3f74939ed477bce980062bc5"
    assert digest(SUITE)=="f467fb5af03e9093d622df3da6f10b4904aee19ac833008236b8d84b5352e8fd"
    assert trial.protocol()==read(LOCK)
    assert previous.protocol()==read(previous.LOCK)
    trial.main("--verify")
    if "--replay" in sys.argv:
        trial.main("--replay")
    details=accounting()
    controls()
    assert details==read(OUT/"accounting.json")
    import kit_names
    kit_names.verify()
    assert observations()==read(OUT/"reverse.json")
    assert page.PAGE.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(page=digest(page.PAGE),widths=[360,1080],tasks=18,external=0)
    for doc in [DOC,trial.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            path=(doc.parent/link).resolve()
            assert path==VER or path.is_file(),path
    tools=[DOC,trial.PLAN,Path(page.page_reconsider.__file__),page.TEMPLATE,Path(prior.__file__),
           *Path(__file__).parent.glob("*_names.py"),*trial.SRC.glob("*.py"),reverse.SOURCE,
           Path(reverse.__file__),Path(algebra_quote.__file__)]
    return dict(format="omnis-names-verification/1",previous=digest(trial.last.OUT/"verification.json"),
                protocol=digest(LOCK),suite=digest(SUITE),compiled=digest(trial.guard.IMAGE),
                classifier=digest(reverse.IMAGE),assignments=len(lines(LOG)),modelCalls=len(lines(RESPONSES)),
                sourceSha256=hashes(ROOT,tools),outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=VER]))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--account" in sys.argv:
        a,b=accounting(),observations()
        for key,value in [("accounting",a),("reverse",b)]:
            path=OUT/(key+".json")
            if not path.exists():
                driver.sealed(path,value)
            assert read(path)==value
            print(key,digest(path))
    else:
        data=verify()
        if "--record" in sys.argv:
            driver.sealed(VER,data)
        assert data==read(VER)
        print("PASS",len(data["outputSha256"]),digest(VER))
