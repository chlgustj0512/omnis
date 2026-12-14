"""Matched consent conditions and program behavior, with identical role lookup."""
from pathlib import Path
from collections import Counter
from unittest.mock import patch
import sys
import trial_spaced as last
import gate_consent as gate
from gate_consent import guard, host as on_host
from trial_spaced import (ROOT,ARMS,SEEDS,MODEL,f,meter,digest,read,seal,lines,literal,
                            schedule,old,controls,GROUPS,HOST,BIN,PACK)
import count_condition
import paired_rom
import acceptance_pages
import analysis_condition

TYPES=["runtime","approved","ordinary","named"]
HERE=Path(__file__).parent
OUT=ROOT/"output/consent-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/CONSENT-PLAN.md"
PROOF=last.OUT/"verification.json"
HISTORY=[*last.HISTORY,last.BASE]
SOURCE=gate.SOURCE
Candidate=gate.guarded()
def protocol():
    assert digest(PROOF)=="901ec4496c131f9ed5bf5ab07db72fd342111d72075407e85f8d506248c6053b"
    assert len(HISTORY)==len(set(HISTORY))==41
    cfg=last.protocol()
    assert cfg==read(last.LOCK)
    for name,h in read(PROOF)["files"].items():
        assert digest(ROOT/name)==h,name
    assets=[PLAN,PROOF,Path(__file__),HERE/"test_consent.py",HERE/"gate_consent.py",SOURCE,
            gate.RULE,gate.dev.PROBE,last.last.kit.SOURCE,HERE/"trial_spaced.py",HERE/"trial_approval.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    assert digest(BIN)==gate.reader.ENGINE and digest(gate.IMAGE)==gate.reader.POLICY
    cfg.update(format="omnis-consent/1",order=13379,bindings={"focus":"spaced","split":"spaced+consent"},
               kinds={k:4 for k in TYPES+["wait-"+v for v in TYPES]},
               question=gate.reader.QUESTION,host=digest(BIN),candidate=digest(SOURCE),rule=digest(gate.IMAGE))
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_consent.py")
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
    assert overlap["previousSuites"]==41 and overlap["requests"]==32 and overlap["sources"]==48
    return cfg,projects*2,cases,overlap


def execute(p,home,project,case,arm,request):
    def fetch(messages,schema,j):
        assert schema==old.base.SCHEMA
        return old.prev.adapter("split",request(messages,old.strict.schema(schema),j),schema)
    records=[]
    class Observe(Candidate if arm=="split" else gate.BASIC):
        def run(self,*args):
            out=super().run(*args)
            records.append(getattr(self,"scope_decision",None))
            return out
    with on_host(),patch.object(f,"Editor",Observe):
        row=f.evaluate(p,home,project,case,arm,fetch)
    decision,=records
    assert (decision is not None)==(arm=="split")
    if decision: assert decision["code"]!=4
    row["policy"]=decision
    row["initialQuestion"]=decision["question"] if decision else None
    return row

def run_project(p,*args):
    return execute(BASE/str(int(p.name)%16),*args)

def play(live):
    inputs=inspect()
    with on_host(),patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                                 RESPONSES=RESPONSES,inspect=lambda:inputs,execute=run_project):
        old.play(live)

def decisions():
    rows={(x["project"],x["seed"],x["arm"]):x for x in lines(LOG)}
    cases=read(SUITE)["cases"]
    pairs=[]
    for i,c in enumerate(cases):
        decision=guard.inspect(c["steps"][0]["request"])
        assert decision["code"]!=4
        for seed in SEEDS:
            a,b=[rows[i,seed,arm] for arm in ARMS]
            assert a["policy"] is None and b["policy"]==decision
            for row in [a,b]:
                if row["verdict"]["saved"]:
                    checks=row["verdict"]["observed"]["conditional"]
                    assert len(checks)==6
                    for n,flag,values in checks:
                        if flag=="false": assert values==[0,0]
            blocked=bool(b["initialQuestion"])
            if blocked:
                assert not b["turns"] and not b["commands"] and b["status"]=="ask"
            else:
                assert a["turns"][0]["reply"]["requestHash"]==b["turns"][0]["reply"]["requestHash"]
            pairs.append(dict(case=i+1,group=c["group"],seed=seed,decision=decision,blocked=blocked,
                 priorWrong=a["verdict"]["saved"] and not a["verdict"]["complete"],
                 priorCorrect=a["verdict"]["complete"] if i<16 else a["verdict"]["asked"]))
    return dict(pairs=pairs,beforeModel=sum(r["blocked"] for r in pairs),policyChecks=64)

def grade_controls():
    with on_host(),patch.object(controls,"t",sys.modules[__name__]):
        return controls.controls()

def totals():
    with patch.multiple(count_condition,t=sys.modules[__name__],OUT=OUT):
        account=count_condition.count()
    cfg,cases=read(LOCK),read(SUITE)["cases"]
    report=acceptance_pages.compare(cfg,cases,account["sessions"])
    details=paired_rom.paired(account,ARMS)
    analysis=analysis_condition.describe(account)
    return {"accounting":account,"acceptance":dict(primary="open",currency=None,groups=report),
            "paired":details,"analysis":analysis,"decisions":decisions()}

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not OUT.exists() and all(not (HERE/(v+"_consent.py")).exists() for v in ("projects","requests"))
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
