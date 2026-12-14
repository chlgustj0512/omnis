"""Independent tally, malformed tool attempts and verifiable file inventory."""
from collections import Counter
import json
import sys
from pathlib import Path
from hashlib import sha256
import trial_grounding as t
from trial_grounding import OUT, ROOT, read, digest, lines, driver


def recount():
    cfg,projects,cases,_=t.inspect()
    rows=lines(t.LOG)
    turns=lines(t.RESPONSES)
    main=read(OUT/"accounting.json")
    assert main==t.report()
    calls=Counter()
    matrix={}
    first={}
    for r in rows:
        i,arm=r["project"],r["arm"]
        group=cases[i]["group"]
        key=group+"/"+arm
        v=r["verdict"]
        ok=v["asked"] if group=="ask" else v["complete"]
        tr=[x for x in turns if x["arm"]==arm and x["project"]==i]
        assert len(tr)==len(r["turns"])<=4 and r["group"]==group
        assert tr[0]["messages"]==[dict(role="system",content=cfg["prompt"]),
                                  dict(role="user",content=cases[i]["steps"][0]["request"])]
        first.setdefault(i,[]).append([x["reply"]["requestHash"] for x in tr])
        counts=matrix.setdefault(key,Counter())
        counts.update(dict(done=int(ok),sessions=1,ms=r["stats"]["ms"],calls=len(tr),
                           native=len(r["commands"]),builds=r["commands"].count("build")))
        assert r["commands"].count("save-literals")==int(v["saved"])
        if v["saved"]:
            assert len(v["observed"]["jobs"])==3 and "음수 요청" in v["observed"]["jobs"][0]
            assert len(v["observed"]["samples"])==7 and len(v["files"])==5
            assert v["complete"]==(v["scope"] and v["behavior"])
        actions=[]
        for j,(step,h) in enumerate(zip(r["turns"],tr)):
            payload=driver.payload(t.MODEL,h["schema"],h["messages"])
            assert sha256(payload).hexdigest()==h["reply"]["requestHash"]
            assert h["reply"]==step["reply"] and h["turn"]==j and h["suite"]==digest(t.SUITE)
            if j:
                prev=r["turns"][j-1]
                assert h["messages"]==tr[j-1]["messages"]+[
                    dict(role="assistant",content=prev["reply"]["answer"]),
                    dict(role="user",content=t.literal.ui.wire(prev["result"]))]
            raw=json.loads(h["reply"]["answer"])
            actions.append(raw.get("tool","invalid"))
            counts.update(dict(input=h["reply"]["input"],output=h["reply"]["output"]))
            if step["event"]=="형식오류":
                counts["malformed"]+=1
            if step["event"]=="편집거절":
                counts["rejected"]+=1
            if isinstance(step["result"],dict) and "추가조회" in step["result"]:
                assert arm=="expand"
                counts["expansions"]+=1
        assert r["reason"]==cases[i]["reason"]
        assert sum(bool(x["action"] and x["action"]["tool"]=="edit") for x in r["turns"])<=cfg["edits"]
        for k,step in enumerate(r["turns"]):
            a=step["action"]
            if a and a["tool"]=="list" and arm=="focus":
                result=step["result"]
                if "편집후보" in result:
                    assert result["변경"]!=result["보호"]
                    assert all(x in cases[i]["steps"][0]["request"] for x in result["요청근거"])
                    assert all(x["target"] not in result["나머지표지"] for x in result["편집후보"])
                    counts["offers"]+=1
                elif "확인필요" in result:
                    counts["unresolved"]+=1
        if v["asked"]:
            action=r["turns"][-1]["action"]
            if action["tool"]=="edit":
                assert r["turns"][-1]["result"]["question"] and "save-literals" not in r["commands"]
                counts["toolQuestion"]+=1
            else:
                assert action["tool"]=="ask"
                counts["modelAsk"]+=1
        counts["validCalls"]+=sum(x["action"] is not None for x in r["turns"])
        counts.update(dict(editAttempts=actions.count("edit"),repeatEdits=max(0,actions.count("edit")-1),
                           repeatList=max(0,actions.count("list")-1),source=actions.count("source"),
                           repeatedAfterError=sum(x["event"] in ("형식오류","편집거절") for x in r["turns"][:-1])))
        calls[key]+=len(tr)
    assert calls.total()==len(turns)
    for key,c in matrix.items():
        group,arm=key.split("/")
        orig=main["results"][group][arm]
        assert c["sessions"]==orig["all"] and c["done"]==orig["completed"]
        for k in ("input","output","native","builds","ms","tools","modelCalls"):
            n=c["calls" if k in ("tools","modelCalls") else k]
            assert round(n,3)==orig["totals"][k]
            if c["done"]:
                assert round(n/c["done"],4)==orig["perSuccess"][k]
            else:
                assert orig["perSuccess"] is None
        c["ms"]=round(c["ms"],3)
    assert all(len(x)==3 and len({v[0] for v in x})==1 for x in first.values())
    part={}
    for reason in cfg["kinds"]:
        part[reason]={}
        for arm in t.ARMS:
            batch=[r for r in rows if r["arm"]==arm and r["reason"]==reason]
            part[reason][arm]=dict(done=sum(r["verdict"]["complete"] for r in batch),
                                   asks=sum(r["verdict"]["asked"] for r in batch),
                                   wrongSave=sum(r["verdict"]["saved"] and not r["verdict"]["complete"] for r in batch),
                                   cases=[r["project"]+1 for r in batch if r["verdict"]["complete"]])
    return dict(counts={k:dict(v) for k,v in matrix.items()},sessions=len(rows),calls=len(turns),
                breakdown=part,allSameInputs=[i+1 for i,x in sorted(first.items()) if x[0]==x[1]==x[2]])


def verify():
    import page_grounding as page
    import re
    cfg=t.protocol()
    assert read(t.LOCK)==cfg and recount()==read(OUT/"audit.json")
    assert t.control()==read(OUT/"control.json")
    assert page.VIEW.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(view=digest(page.VIEW),cases=18,widths=[360,1080],external=0)
    doc=ROOT/"docs/implementation/AI-EDIT-117.md"
    for p in (doc,t.PLAN):
        for link in re.findall(r"\]\((.*?)\)",p.read_text("utf8")):
            target=(p.parent/link).resolve()
            assert target==OUT/"verification.json" or target.is_file(),target
    files=[doc,Path(__file__),ROOT/"tests/screen_blocks.py",Path(page.__file__),
           ROOT/"tests/projects_grounding.py",ROOT/"tests/requests_grounding.py",*OUT.rglob("*")]
    marks={p.relative_to(ROOT).as_posix():digest(p) for p in files if p.is_file() and p.name!="verification.json"}
    return dict(format="omnis-grounding-proof/1",model=cfg["hash"],files={**cfg["files"],**marks},
                summary=read(OUT/"accounting.json")["results"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--count" in sys.argv:
        data=recount()
        t.seal(OUT/"audit.json",data)
        print(data["breakdown"])
    else:
        data=verify()
        path=OUT/"verification.json"
        if "--record" in sys.argv:
            t.seal(path,data)
        assert data==read(path)
        print("PASS",len(data["files"]),digest(path))
