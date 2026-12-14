"""Independent tally, malformed tool attempts and verifiable file inventory."""
from collections import Counter
import json
import sys
from pathlib import Path
from hashlib import sha256
import trial_reach as t
from trial_reach import OUT, ROOT, read, digest, lines, driver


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
        assert actions.count("edit")<=cfg["edits"] or any(x["event"]=="형식오류" for x in r["turns"])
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
    assert all(len(x)==2 and x[0][0]==x[1][0] for x in first.values())
    return dict(counts={k:dict(v) for k,v in matrix.items()},sessions=len(rows),calls=len(turns),
                bothSameInputs=[i+1 for i,(a,b) in sorted(first.items()) if a==b])


def verification():
    cfg=t.protocol()
    import re
    import page_reach,post_reach
    view=OUT/"OMNIS_함께쓰는계산.html"
    assert view.read_bytes()==page_reach.page()
    assert read(OUT/"screen.json")==dict(view=digest(view),cases=12,widths=[360,1080],external=0)
    assert read(OUT/"evidence.json")==post_reach.check()
    assert read(OUT/"control.json")==t.control()
    for doc in (ROOT/"docs/implementation/AI-EDIT-116.md",t.PLAN):
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==OUT/"verification.json" or target.is_file(),target
    items=[ROOT/"tests/path_reach.py",*(OUT/"as-tested").rglob("*"),*t.BASE.rglob("*"),*OUT.glob("*.json"),*OUT.glob("*.html"),
           Path(post_reach.__file__),Path(post_reach.veto.__file__),Path(post_reach.intent.__file__),
           ROOT/"tests/screen_relocation.py",
           Path(__file__),ROOT/"tests/requests_reach.py",ROOT/"tests/projects_reach.py",
           ROOT/"docs/implementation/AI-EDIT-116.md",ROOT/"tests/page_reach.py"]
    marks={p.relative_to(ROOT).as_posix():digest(p) for p in items if p.name!="verification.json" and not p.is_dir()}
    assert read(OUT/"audit.json")==recount()
    return dict(format="omnis-reach-proof/1",model=cfg["hash"],files={**cfg["files"],**marks},
                results=read(OUT/"accounting.json")["results"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--count" in sys.argv:
        data=recount()
        print(data)
        t.seal(OUT/"audit.json",data)
    else:
        data=verification()
        path=OUT/"verification.json"
        if "--record" in sys.argv:
            t.seal(path,data)
        assert data==read(path)
        print("PASS",len(data["files"]),digest(path))
