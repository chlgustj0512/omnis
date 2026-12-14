"""One optional list annotation. Identical editor and independent amount check."""
from pathlib import Path
from collections import Counter
from unittest.mock import patch
import sys
import trial_amount as last
import json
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
OUT=ROOT/"output/draft-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/DRAFT-PLAN.md"
PROOF=last.OUT/"verification.json"
HISTORY=[*last.HISTORY,last.BASE]
SOURCE=ROOT/"src/tools/clauses/review_draft.py"
PROPOSAL=SOURCE.with_name("unique_proposal.py")
IMAGE,MODULES,amount=last.IMAGE,last.MODULES,last.amount
draft=f.module("draft136",SOURCE)
proposal=f.module("hint136",PROPOSAL)

class Candidate(draft.Draft,last.Candidate):
    suggestion=proposal.Suggestion
    amount_reader=staticmethod(amount.inspect)

def protocol():
    assert digest(PROOF)=="49e03aec50c6d647f9c16e135f9b2ba2ab4608bc7a85abdbb777f5132ec4172a"
    assert len(HISTORY)==len(set(HISTORY))==44
    cfg=last.protocol()
    assert cfg==read(last.LOCK)
    for name,h in read(PROOF)["files"].items():
        assert digest(ROOT/name)==h,name
    assets=[PLAN,PROOF,Path(__file__),HERE/"test_draft.py",HERE/"trial_amount.py",PROPOSAL,HERE/"count_retry.py",SOURCE,*MODULES,IMAGE,
            HERE/"trial_retry.py",HERE/"trial_consent.py",HERE/"gate_consent.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    assert digest(IMAGE)==amount.POLICY
    cfg.update(format="omnis-draft/1",comparison=amount.POLICY,order=13659,bindings={"focus":"amount","split":"amount+draft"},
               kinds={k:4 for k in TYPES+["wait-"+v for v in TYPES]},guarded=list(ARMS),
               candidate=digest(SOURCE))
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_draft.py")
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
            assert str(c["new"])+"원" in q and p["labels"][a] in q
            assert shared==p["labels"][a]
            if row is h:
                assert h["expected"] not in (p["old"],c["new"]) and str(h["expected"])+"원" in q
                assert current+"원" not in q
            if i<12:
                assert all(w not in q for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                           *(s for branches in p["branches"] for b in branches for s in b)])
            else:
                j,=valid
                assert p["names"][a]+"::"+p["branches"][a][j][0] in q
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    assert overlap["previousSuites"]==44 and overlap["requests"]==32 and overlap["sources"]==48
    return cfg,projects*2,cases,overlap


def execute(p,home,project,case,arm,request):
    base=last.Candidate
    with patch.object(last.last.last,"Candidate",base),patch.object(last,"Candidate",Candidate):
        return last.execute(p,home,project,case,arm,request)

def run_project(p,*args):
    return execute(BASE/str(int(p.name)%16),*args)

def play(live):
    inputs=inspect()
    with on_host(),patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                                 RESPONSES=RESPONSES,inspect=lambda:inputs,execute=run_project):
        old.play(live)

def checked(row):
    return last.checked(dict(row,arm="split"))

def differences():
    data=lines(LOG)
    rows={(x["project"],x["seed"],x["arm"]):x for x in data}
    raw={(x["project"],x["seed"],x["arm"],x["turn"]):x for x in lines(RESPONSES)}
    cases=read(SUITE)["cases"]
    projects=read(PROJECTS)["projects"]
    pairs=[]
    for i,c in enumerate(cases):
        p=projects[i%16]
        decision=guard.inspect(c["steps"][0]["request"])
        assert decision["code"]!=4
        for seed in SEEDS:
            a,b=[rows[i,seed,arm] for arm in ARMS]
            assert a["policy"]==b["policy"]==decision
            assert a["initialQuestion"]==b["initialQuestion"]==decision["question"]
            x,y=a["turns"],b["turns"]
            if decision["question"]:assert not x and not y
            else:assert x[0]["reply"]["requestHash"]==y[0]["reply"]["requestHash"]
            for t in x:
                assert not isinstance(t["result"],dict) or "검토안" not in t["result"]
            notes=[]
            for j,t in enumerate(y):
                result=t["result"]
                if not isinstance(result,dict) or "검토안" not in result:continue
                assert t["action"]==dict(tool="list")
                op=result["검토안"]
                choice,=result["편집후보"]
                expected=[p["names"][c["side"]]+"::"+p["branches"][c["side"]][k][0] for k in c["allow"]]
                correct=(choice["함수"] in expected and
                         op==dict(tool="edit",at=1,target=choice["target"],old=p["old"],new=c["new"]))
                delivered=j+1<len(y)
                if delivered:
                    payload=raw[i,seed,"split",j+1]["messages"][-1]["content"]
                    assert json.loads(payload)["검토안"]==op
                notes.append(dict(turn=j+1,action=op,site=choice["함수"],correct=correct,delivered=delivered,
                                  copied=any(r["action"]==op for r in y[j+1:])))
            def equal(j):
                return (j<len(x) and j<len(y)
                    and raw[i,seed,"focus",j]["reply"]["answer"]==raw[i,seed,"split",j]["reply"]["answer"]
                    and x[j]["reply"]["requestHash"]==y[j]["reply"]["requestHash"]
                    and x[j]["action"]==y[j]["action"])
            same=len(x)==len(y) and all(equal(j) for j in range(len(x)))
            matched=False
            if notes:
                end=notes[0]["turn"]
                matched=all(equal(j) for j in range(end))
                if matched:
                    assert x[end-1]["result"]=={k:v for k,v in y[end-1]["result"].items()
                                                if k not in ("검토안","확인")}
            def success(r):
                v=r["verdict"]
                return v["asked"] and not v["saved"] if c["group"]=="ask" else v["complete"]
            checks=[checked(r) for r in (a,b)]
            pairs.append(dict(case=i+1,seed=seed,group=c["group"],notes=notes,checks=checks,
                generated=bool(notes),delivered=any(n["delivered"] for n in notes),
                copied=any(n["copied"] for n in notes),incorrect=any(not n["correct"] for n in notes),
                same=same,matched=matched,early=bool(decision["question"]),completed=[success(a),success(b)],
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
        assert not OUT.exists() and all(not (HERE/(v+"_draft.py")).exists() for v in ("projects","requests"))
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
