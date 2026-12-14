"""Identical preflight and selection. Only the final amount comparison differs."""
from pathlib import Path
from collections import Counter
from unittest.mock import patch
import sys
import trial_retry as last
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
OUT=ROOT/"output/amount-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/AMOUNT-PLAN.md"
PROOF=last.OUT/"verification.json"
HISTORY=[*last.HISTORY,last.BASE]
SOURCE=ROOT/"src/tools/clauses/amount_guard.py"
MODULES=[SOURCE.parents[1]/(name+".omni") for name in ("수읽기","문장단서","금액요청")]
IMAGE=ROOT/"build/amount135b.obc"
amount=f.module("amount135",SOURCE)
class Candidate(amount.AmountGuard,last.last.Candidate):
    amount_image=IMAGE

def protocol():
    assert digest(PROOF)=="f43403ef29e9f59d2f3a18fab8de4c7e7b39cc404090fd6a1e1166c306a16196"
    assert len(HISTORY)==len(set(HISTORY))==43
    cfg=last.protocol()
    assert cfg==read(last.LOCK)
    for name,h in read(PROOF)["files"].items():
        assert digest(ROOT/name)==h,name
    assets=[PLAN,PROOF,Path(__file__),HERE/"test_amount.py",HERE/"count_retry.py",SOURCE,*MODULES,IMAGE,
            HERE/"trial_retry.py",HERE/"trial_consent.py",HERE/"gate_consent.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    assert digest(IMAGE)==amount.POLICY
    cfg.update(format="omnis-amount/1",comparison=amount.POLICY,order=13509,bindings={"focus":"consent","split":"consent+amount"},
               kinds={k:4 for k in TYPES+["wait-"+v for v in TYPES]},guarded=list(ARMS),
               candidate=digest(SOURCE))
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_amount.py")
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
    assert overlap["previousSuites"]==43 and overlap["requests"]==32 and overlap["sources"]==48
    return cfg,projects*2,cases,overlap


def execute(p,home,project,case,arm,request):
    with patch.object(last,"Candidate",Candidate):
        return last.execute(p,home,project,case,arm,request)

def run_project(p,*args):
    return execute(BASE/str(int(p.name)%16),*args)

def play(live):
    inputs=inspect()
    with on_host(),patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                                 RESPONSES=RESPONSES,inspect=lambda:inputs,execute=run_project):
        old.play(live)

def checked(row):
    notes=[]
    for j,turn in enumerate(row["turns"]):
        result=turn["result"]
        if not isinstance(result,dict): continue
        assert result.get("error")!="E_AMOUNT_CHECK"
        if "amount" not in result:
            assert row["arm"]=="focus" or result.get("status")!="saved"
            continue
        assert row["arm"]=="split" and j==len(row["turns"])-1
        op=turn["action"]
        assert op["tool"]=="edit"
        status=result["status"]
        check=result["amount"]
        assert status==("ask" if check["code"] else "saved")
        if status=="ask":assert result["question"]==check["question"] and "change" not in result
        notes.append(dict(turn=j+1,old=op["old"],new=op["new"],**check))
    return notes

def differences():
    rows={(x["project"],x["seed"],x["arm"]):x for x in lines(LOG)}
    raw={(x["project"],x["seed"],x["arm"],x["turn"]):x for x in lines(RESPONSES)}
    cases=read(SUITE)["cases"]
    pairs=[]
    for i,c in enumerate(cases):
        decision=guard.inspect(c["steps"][0]["request"])
        assert decision["code"]!=4
        for seed in SEEDS:
            a,b=[rows[i,seed,arm] for arm in ARMS]
            assert a["policy"]==b["policy"]==decision and not checked(a)
            assert a["initialQuestion"]==b["initialQuestion"]==decision["question"]
            x,y=a["turns"],b["turns"]
            if decision["question"]:assert not x and not y
            else:assert x[0]["reply"]["requestHash"]==y[0]["reply"]["requestHash"]
            notes=checked(b)
            same=bool(x) and len(x)==len(y) and all(
                raw[i,seed,"focus",j]["reply"]["answer"]==raw[i,seed,"split",j]["reply"]["answer"]
                and l["reply"]["requestHash"]==r["reply"]["requestHash"] and l["action"]==r["action"]
                for j,(l,r) in enumerate(zip(x,y)))
            if same and notes:assert a["verdict"]["saved"]
            def success(r):
                v=r["verdict"]
                return v["asked"] and not v["saved"] if c["group"]=="ask" else v["complete"]
            pairs.append(dict(case=i+1,seed=seed,group=c["group"],notes=notes,
                checked=bool(notes),blocked=bool(notes and notes[0]["code"]),same=same,
                matched=bool(notes and same),early=bool(decision["question"]),completed=[success(a),success(b)],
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
        assert not OUT.exists() and all(not (HERE/(v+"_amount.py")).exists() for v in ("projects","requests"))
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
