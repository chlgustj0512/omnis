"""Controlled test of request evidence before and after the model picks a site."""
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from itertools import permutations
from random import Random
import trial_reach as old
import post_reach as post
from trial_reach import (ROOT, Path, sys, perf_counter, patch, driver, run, read, digest,
                         f, literal, lines, seal, tempfile, MODEL)

OUT=ROOT/"output/grounding-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/GROUNDING-PLAN.md"
ARMS=("direct","guard","focus")
GROUPS=dict(open=12,located=2,ask=4)
HISTORY=[*old.HISTORY,old.BASE]
SOURCE=ROOT/"src/tools/사용처범위.omni"
IMAGE=ROOT/"output/target-choice-0.23/scope.obc"
focus=f.module("usage_focus",ROOT/"src/tools/usage_focus.py")


class Filtered(focus.Focus,f.Editor):
    scope_image=IMAGE
    scope_digest="3682b371a1d9fa01201ab1d05b515f54809c095e7ceaffec4036ffb9d6d5711d"


READERS=dict(direct=f.Editor,guard=post.Guard,focus=Filtered)


def evaluate(p,folder,project,case,arm,fetch):
    with patch.object(f,"Editor",READERS[arm]):
        result=f.evaluate(p,folder,project,case,arm,fetch)
    assert not any("추가조회" in turn["result"] for turn in result["turns"])
    result["reason"]=case["reason"]
    return result


def protocol():
    cfg=old.protocol()
    prior=old.OUT/"verification.json"
    assert digest(prior)=="7e433d2fc8bad5eaae5f262890b6b30146dd755ad8ddd56dc7681c4159274118"
    assert digest(IMAGE)==Filtered.scope_digest
    files=[Path(__file__),PLAN,prior,SOURCE,IMAGE,ROOT/"tests/test_grounding.py",
           *(Path(m.__file__) for m in (post,post.veto,post.intent,focus))]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in files})
    cfg.update(format="grounding/1",groups=GROUPS,arms=list(ARMS),order=11719,
               kinds=dict(early=4,late=4,both=4,named=2,missing=4))
    return cfg


def inspect():
    cfg=read(LOCK)
    assert cfg==protocol()
    corpus,suite=read(PROJECTS),read(SUITE)
    assert corpus["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for k,doc in (("projects",corpus),("requests",suite)):
        assert doc["builder"]==digest(ROOT/f"tests/{k}_grounding.py")
    projects,cases=corpus["projects"],suite["cases"]
    assert len(projects)==len(cases) and Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert len({c["steps"][0]["request"] for c in cases})==len(cases)
    assert sum(len(c["allow"])>1 for c in cases if c["group"]=="open")>=3
    for i,(p,c) in enumerate(zip(projects,cases)):
        assert literal.files(BASE/str(i))==p["files"]
        assert len(c["steps"])==1 and set(c["steps"][0])=={"request"}
        text=c["steps"][0]["request"]
        side=c["side"]
        if c["group"]=="ask":
            assert side is None and not c["allow"] and c["reason"]=="missing"
            assert all(s not in text for s in p["roles"]+p["names"]+p["labels"])
            continue
        assert side in (0,1) and c["allow"] and c["new"]!=p["old"]
        valid=set(range(len(p["branches"][side])))-{p["shared"][side]}
        if c["group"]=="open":
            assert set(c["allow"])==valid
            assert all(word not in text for word in [*p["names"],p["func"],p["audit"],".omni","::",
                       *(s for branches in p["branches"] for b in branches for s in b)])
            name=p["labels"][side]
            assert name in text
            if c["reason"]=="early":
                assert text.startswith(name)
            elif c["reason"]=="late":
                assert text.index(name)>2
            else:
                assert c["reason"]=="both" and p["labels"][1-side] in text
        else:
            j,=c["allow"]
            assert j in valid and p["names"][side]+"::"+p["branches"][side][j][0] in text
    overlap=run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


def schedule(cfg,cases):
    rng=Random(cfg["order"])
    orders=list(permutations(ARMS))
    for j,i in enumerate(rng.sample(range(len(cases)),len(cases))):
        for arm in orders[j%len(orders)]:
            yield i,arm


def play(live):
    cfg,projects,cases,screen=inspect()
    suite=digest(SUITE)
    assert screen==read(OUT/"overlap.json")
    started=BASE/"started.json"
    if live:
        assert not any(p.exists() for p in (started,LOG,RESPONSES))
        seal(started,dict(protocol=digest(LOCK),suite=suite))
    assert read(started)==dict(protocol=digest(LOCK),suite=suite)
    rows,turns=([],[]) if live else (lines(LOG),lines(RESPONSES))
    cursor=0
    with driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[MODEL]==cfg["hash"]
            t=perf_counter()
            driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,
                                    keep_alive="10m",options=cfg["options"]))
            seal(BASE/"load.json",dict(model=tags[MODEL],ms=round((perf_counter()-t)*1000,3)))
        for pos,(i,arm) in enumerate(schedule(cfg,cases)):
            def fetch(messages,schema,j):
                nonlocal cursor
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert schema==cfg["schema"] and j<cfg["turns"]
                reply=driver.captured(messages,driver.SEED,MODEL,schema) if live else turns[cursor]["reply"]
                row=dict(project=i,arm=arm,turn=j,suite=suite,messages=list(messages),schema=schema,reply=reply)
                if live:
                    run.append(RESPONSES,row)
                else:
                    assert turns[cursor]==row
                cursor+=1
                payload=driver.payload(MODEL,schema,messages)
                assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert reply["requestHash"]==sha256(payload).hexdigest() and reply["requestBytes"]==len(payload)
                return reply
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                r=evaluate(BASE/str(i),Path(d),projects[i],cases[i],arm,fetch)
            r.update(project=i,suite=suite)
            if live:
                run.append(LOG,r)
            else:
                r["stats"]["ms"]=rows[pos]["stats"]["ms"]
                assert r==rows[pos],(i,arm)
            print(pos+1,i+1,arm,r["status"],r["verdict"]["complete"],flush=True)
        if not live:
            assert len(rows)==len(cases)*len(ARMS) and cursor==len(turns)


def control():
    # Replay only actually identical prompts. An early stop needs no invented reply.
    _,projects,cases,_=inspect()
    records=[]
    turns=lines(RESPONSES)
    for i,case in enumerate(cases):
        trace=[h for h in turns if h["project"]==i and h["arm"]=="direct"]
        for arm in ("guard","focus"):
            used=[]
            def fetch(m,s,j):
                if j>=len(trace) or trace[j]["messages"]!=m or trace[j]["schema"]!=s:
                    raise old.Changed
                used.append(j)
                return trace[j]["reply"]
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                try:
                    r=evaluate(BASE/str(i),Path(d),projects[i],case,arm,fetch)
                    end=dict(status=r["status"],saved=r["verdict"]["saved"],complete=r["verdict"]["complete"])
                except old.Changed:
                    end="different-input"
            assert used
            records.append(dict(case=i+1,arm=arm,identical=len(used),outcome=end))
    return records


def report():
    cfg,projects,cases,_=inspect()
    rows=lines(LOG)
    assert [(r["project"],r["arm"]) for r in rows]==list(schedule(cfg,cases))
    totals={}
    for group,size in GROUPS.items():
        totals[group]={}
        for arm in ARMS:
            batch=[r for r in rows if r["arm"]==arm and r["group"]==group]
            assert len(batch)==size
            count=sum(r["verdict"]["asked" if group=="ask" else "complete"] for r in batch)
            costs={k:round(sum(r["stats"][k] for r in batch),3) for k in batch[0]["stats"]}
            totals[group][arm]=dict(completed=count,all=size,rate=count/size,totals=costs,
                perSuccess={k:round(v/count,4) for k,v in costs.items()} if count else None,
                wrongSave=sum(r["verdict"]["saved"] and not r["verdict"]["complete"] for r in batch),
                asks=sum(r["verdict"]["asked"] for r in batch))
    pairs=[]
    for i,c in enumerate(cases):
        ordered=[next(r for r in rows if r["project"]==i and r["arm"]==arm) for arm in ARMS]
        pairs.append(dict(case=i+1,group=c["group"],reason=c["reason"],
                          complete=[r["verdict"]["complete"] for r in ordered],
                          asked=[r["verdict"]["asked"] for r in ordered],
                          saved=[r["verdict"]["saved"] for r in ordered],
                          sameFirst=all(r["turns"][0]["action"]==ordered[0]["turns"][0]["action"] for r in ordered)))
    return dict(results=totals,pairs=pairs,protocol=digest(LOCK),trials=digest(LOG),responses=digest(RESPONSES))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not (ROOT/f"tests/{k}_grounding.py").exists() for k in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        audit=inspect()[3]
        seal(OUT/"overlap.json",audit)
        print(audit)
    elif mode in ("--live","--replay"):
        play(mode=="--live")
    elif mode=="--record":
        seal(OUT/"control.json",control())
        seal(OUT/"accounting.json",report())
        print(report()["results"]["open"])
    else:
        raise ValueError(mode)
