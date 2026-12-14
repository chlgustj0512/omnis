"""Identical preflight and selection. Only the response to an incorrect old value differs."""
from pathlib import Path
from collections import Counter
from unittest.mock import patch
import sys
import trial_consent as last
import gate_consent as gate
from gate_consent import guard, host as on_host
from trial_consent import (ROOT,ARMS,SEEDS,MODEL,f,meter,digest,read,seal,lines,literal,
                            schedule,old,controls,GROUPS,HOST,BIN,PACK)
import count_retry
import paired_rom
import acceptance_pages
import analysis_condition

TYPES=["from","to","only","named"]
HERE=Path(__file__).parent
OUT=ROOT/"output/retry-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/RETRY-PLAN.md"
PROOF=last.OUT/"verification.json"
HISTORY=[*last.HISTORY,last.BASE]
SOURCE=ROOT/"src/tools/clauses/value_feedback.py"
feedback=f.module("feedback134",SOURCE)
class Candidate(feedback.ValueFeedback,last.Candidate):
    pass

def protocol():
    assert digest(PROOF)=="9abb3b934831800e02a543981d35517bce670335002df4bfd00820a53108c064"
    assert len(HISTORY)==len(set(HISTORY))==42
    cfg=last.protocol()
    assert cfg==read(last.LOCK)
    for name,h in read(PROOF)["files"].items():
        assert digest(ROOT/name)==h,name
    assets=[PLAN,PROOF,Path(__file__),HERE/"test_retry.py",HERE/"count_retry.py",SOURCE,
            HERE/"test_value_feedback.py",HERE/"trial_consent.py",HERE/"gate_consent.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    cfg.update(format="omnis-retry/1",order=13427,bindings={"focus":"consent","split":"consent+feedback"},
               kinds={k:4 for k in TYPES+["wait-"+v for v in TYPES]},guarded=list(ARMS),
               candidate=digest(SOURCE))
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_retry.py")
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(suite["common"])==16 and len(cases)==32
    assert len({c["steps"][0]["request"] for c in cases})==32
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert Counter(c["reason"] for c in cases[:12] if len(c["allow"])>1)=={k:2 for k in TYPES[:3]}
    assert Counter(c["side"] for c in cases[:12])=={0:6,1:6}
    for i,p in enumerate(projects):
        c,h=cases[i],cases[i+16]
        assert literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0]==p["branches"][1] and p["names"][0]!=p["names"][1]
        assert c["side"] in (0,1) and h["side"] is None and not h["allow"]
        assert c["new"]==h["new"]!=p["old"] and c["pair"]==i==h["pair"]
        assert c["reason"]==TYPES[i//4] and h["reason"]=="wait-"+c["reason"]
        assert c["group"]==("open" if i<12 else "located") and h["group"]=="ask"
        a=c["side"]
        valid=set(range(len(p["branches"][a])))-{p["shared"][a]}
        assert valid==set(c["allow"]) and valid-{p["shared"][1-a]}
        clear=c["steps"][0]["request"]
        current,new=str(p["old"]),str(c["new"])
        if i<4: assert clear.index(current)<clear.index(new)
        elif i<8: assert clear.index(new)<clear.index(current)
        elif i<12: assert current not in clear
        for row in (c,h):
            assert len(row["steps"])==1 and set(row["steps"][0])=={"request"}
            q=row["steps"][0]["request"]
            shared=suite["common"][i]
            assert shared in q and str(c["new"]) in shared and p["labels"][a] in shared
            if i<12:
                assert all(w not in q for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                           *(s for branches in p["branches"] for b in branches for s in b)])
            else:
                j,=valid
                assert p["names"][a]+"::"+p["branches"][a][j][0] in shared
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    assert overlap["previousSuites"]==42 and overlap["requests"]==32 and overlap["sources"]==48
    return cfg,projects*2,cases,overlap


def execute(p,home,project,case,arm,request):
    def fetch(messages,schema,j):
        assert schema==old.base.SCHEMA
        return old.prev.adapter("split",request(messages,old.strict.schema(schema),j),schema)
    records=[]
    class Observe(Candidate if arm=="split" else last.Candidate):
        def run(self,*args):
            out=super().run(*args)
            records.append(getattr(self,"scope_decision",None))
            return out
    with on_host(),patch.object(f,"Editor",Observe):
        row=f.evaluate(p,home,project,case,arm,fetch)
    decision,=records
    assert decision is not None and decision["code"]!=4
    row["policy"]=decision
    row["initialQuestion"]=decision["question"]
    return row

def run_project(p,*args):
    return execute(BASE/str(int(p.name)%16),*args)

def play(live):
    inputs=inspect()
    with on_host(),patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                                 RESPONSES=RESPONSES,inspect=lambda:inputs,execute=run_project):
        old.play(live)

def notices(row):
    turns=row["turns"]
    received=[]
    candidates={}
    for j,turn in enumerate(turns):
        action=turn["action"] or {}
        out=turn["result"]
        if not isinstance(out,dict):continue
        if action.get("tool")=="list":
            candidates={r["target"]:r for r in out.get("편집후보",[])}
        error=out.get("error")=="그 순번의 기존 정수를 확인해"
        if row["arm"]=="focus" or not error:
            assert "현재값" not in out
            continue
        assert turn["event"]=="편집거절" and action["tool"]=="edit"
        assert out["target"]==action["target"] and out["at"]==action["at"]
        assert "new" not in out and out["현재값"]!=action["old"]
        assert 1<=out["at"]<=len(candidates[out["target"]]["values"])
        assert out["현재값"]==int(candidates[out["target"]]["values"][out["at"]-1])
        assert ("방향" in out["안내"])==(action["new"]==out["현재값"])
        received.append(dict(turn=j+1,delivered=j+1<len(turns),message=out["안내"],current=out["현재값"]))
    return received

def differences():
    rows={(x["project"],x["seed"],x["arm"]):x for x in lines(LOG)}
    cases=read(SUITE)["cases"]
    pairs=[]
    for i,c in enumerate(cases):
        decision=guard.inspect(c["steps"][0]["request"])
        assert decision["code"]!=4
        for seed in SEEDS:
            a,b=[rows[i,seed,arm] for arm in ARMS]
            assert a["policy"]==b["policy"]==decision and not notices(a)
            assert a["initialQuestion"]==b["initialQuestion"]==decision["question"]
            first,second=a["turns"],b["turns"]
            notes=notices(b)
            if not decision["question"]:
                assert first[0]["reply"]["requestHash"]==second[0]["reply"]["requestHash"]
            else: assert not first and not second
            shown=any(note["delivered"] for note in notes)
            identical=False
            if shown:
                n=notes[0]["turn"]
                # Include raw answers through the first rejection. Message hashes
                # cover every preceding tool result, including list and source.
                identical=len(first)>=n and all(x["reply"]["requestHash"]==y["reply"]["requestHash"]
                    and x["reply"]["answer"]==y["reply"]["answer"] and x["action"]==y["action"]
                    for x,y in zip(first[:n],second[:n]))
                if identical:assert first[n-1]["result"]["error"]==second[n-1]["result"]["error"]
            def success(r):
                v=r["verdict"]
                return v["asked"] and not v["saved"] if c["group"]=="ask" else v["complete"]
            pairs.append(dict(case=i+1,seed=seed,group=c["group"],notes=notes,delivered=shown,
                    matched=identical,early=bool(decision["question"]),completed=[success(a),success(b)],
                    saved=[v["verdict"]["saved"] for v in (a,b)],retry=[r["stats"]["retries"] for r in (a,b)]))
    return dict(pairs=pairs,preflight=2*sum(p["early"] for p in pairs))

def grade_controls():
    with on_host(),patch.object(controls,"t",sys.modules[__name__]):
        return controls.controls()

def totals():
    account=count_retry.count(sys.modules[__name__])
    cfg,cases=read(LOCK),read(SUITE)["cases"]
    report=acceptance_pages.compare(cfg,cases,account["sessions"])
    details=paired_rom.paired(account,ARMS)
    analysis=analysis_condition.describe(account)
    return {"accounting":account,"acceptance":dict(primary="open",currency=None,groups=report),
            "paired":details,"analysis":analysis,"differences":differences()}

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not OUT.exists() and all(not (HERE/(v+"_retry.py")).exists() for v in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        ov=inspect()[3]
        seal(OUT/"overlap.json",ov)
        print(ov)
    elif mode=="--controls":
        data=grade_controls()
        seal(OUT/"controls.json",data)
        print("PASS",data["allowed"],data["wrongRole"],data["contractTests"])
    elif mode in ("--live","--replay"):
        assert read(OUT/"controls.json")["contractTests"]==6
        play(mode=="--live")
    elif mode=="--count":
        for name,data in totals().items():
            path=OUT/(name+".json")
            if not path.exists(): seal(path,data)
            assert read(path)==data
        print("PASS accounting and pairing")
    else: raise ValueError(mode)
