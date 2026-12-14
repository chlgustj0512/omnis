"""Audit all three cohorts against the locked schedule before comparing arms.
No new model calls. Reuse the experiment's verdicts, accounting and aggregation.
"""
from collections import Counter
from math import isfinite
import sys
from build_pages import BASE,digest
from check_frames import read,driver
from count_separate import roll
from paired_rom import paired
import trial_condition as t
import count_condition

COSTS=("input","output","tools","ms","lookups","denied","retries","builds","native","modelCalls")
GROUPS=("open","located","ask")

def compare(cfg,cases,rows):
    arms,seeds=cfg["arms"],cfg["seeds"]
    assert len(set(arms))==len(arms)==2 and len(set(seeds))==len(seeds)>0
    assert Counter(c["group"] for c in cases)==cfg["groups"] and set(cfg["groups"])==set(GROUPS)
    expected={(i,s,a):case["group"] for i,case in enumerate(cases,1) for s in seeds for a in arms}
    def take(stats):
        if stats is None: return None
        return {k:stats.get(k,0) for k in COSTS}
    table={}
    for row in rows:
        key=row["case"],row["seed"],row["arm"]
        assert key in expected and key not in table and expected[key]==row["group"]
        stats=row["stats"]
        assert all(type(stats[k]) in (int,float) and isfinite(stats[k]) and stats[k]>=0 for k in COSTS)
        assert stats["ms"]>0 and stats["tools"]<=cfg["turns"] and stats["retries"]<cfg["edits"]
        assert type(row["ok"])==bool and not (row["ok"] and row["wrong"])
        if row["ok"]:
            assert (row["status"]=="ask" if row["group"]=="ask" else row["status"]=="saved")
        table[key]=row
    assert table.keys()==expected.keys()
    result={}
    for g in GROUPS:
        indices=[i for i,c in enumerate(cases,1) if c["group"]==g]
        report={}
        for arm in arms:
            subset=[table[i,s,arm] for i in indices for s in seeds]
            out=roll(subset)
            summary={k:out[k] for k in ("done","count","rate","wrong","questions")}
            for k in ("totals","failed","perSuccess"):
                summary[k]=take(out[k])
            summary["allRepeatsCorrect"]=sum(all(table[i,s,arm]["ok"] for s in seeds) for i in indices)
            summary["beforeModel"]=sum(r["stats"]["modelCalls"]==0 for r in subset)
            report[arm]=summary
        left,right=arms
        wins={a:[(i,s) for i in indices for s in seeds if table[i,s,a]["ok"] and
                 not table[i,s,arms[1-arms.index(a)]]["ok"]] for a in arms}
        delta=report[right]["done"]-report[left]["done"]
        assert delta==len(wins[right])-len(wins[left])
        costDelta=None
        if report[left]["done"] and report[right]["done"]:
            costDelta={k:round(report[right]["totals"][k]/report[right]["done"]-
                               report[left]["totals"][k]/report[left]["done"],4) for k in COSTS}
        result[g]=dict(tasks=len(indices),attemptsPerArm=len(indices)*len(seeds),arms=report,
                       wins={a:[list(k) for k in keys] for a,keys in wins.items()},deltaDone=delta,
                       deltaPerSuccess=costDelta)
    return result

def check():
    cfg,cases=read(t.LOCK),read(t.SUITE)["cases"]
    account=count_condition.count()
    assert account==read(t.OUT/"accounting.json") and account["protocol"]==digest(t.LOCK)
    rows=account["sessions"]
    result=compare(cfg,cases,rows)
    a,b=cfg["arms"]
    assert paired(account,cfg["arms"])["unmatchedOutcomes"]==[dict(case=6,seed=17,winner=a)]
    for g in GROUPS:
        for arm in cfg["arms"]:
            actual=result[g]["arms"][arm]
            original=account["groups"][g][arm]
            for k in ("done","count","wrong"):
                assert actual[k]==original[k]
            for k in ("failed","totals","perSuccess"):
                assert all(actual[k][m]==original[k].get(m,0) for m in COSTS)
    # A symmetric loss of an entire seed, group or failed task may leave two
    # apparently comparable tables. Require independently scheduled entries.
    controls={}
    for group in GROUPS:
        victim=next(r for r in rows if r["group"]==group and not r["ok"])
        controls[group+"-both"]=[r for r in rows if r["case"]!=victim["case"]]
        controls[group+"-duplicate"]=rows+[victim]
        controls[group+"-relabel"]=[dict(r,group="ask" if group!="ask" else "open") if r is victim else r for r in rows]
    controls["seed"]=[r for r in rows if r["seed"]!=cfg["seeds"][0]]
    controls["no-clock"]=[dict(rows[0],stats=dict(rows[0]["stats"],ms=0)),*rows[1:]]
    controls["early"]=[r for r in rows if r["stats"]["modelCalls"]]
    for name,modified in controls.items():
        try: compare(cfg,cases,modified)
        except AssertionError: continue
        raise AssertionError(name)
    zero=compare(cfg,cases,[dict(r,ok=False) if r["arm"]==b and r["group"]=="open" else r for r in rows])
    assert zero["open"]["arms"][b]["perSuccess"] is None and zero["open"]["deltaPerSuccess"] is None
    assert zero["open"]["arms"][b]["failed"]==result["open"]["arms"][b]["totals"]
    return dict(protocol=digest(t.LOCK),suite=digest(t.SUITE),source=digest(t.OUT/"accounting.json"),
                conditions={k:cfg[k] for k in ("model","hash","seeds","arms","turns","edits")},
                historicalOnly=True,newModelCalls=0,currency=None,controls=[*controls,"no-success"],
                primary="open",groups=result)

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    data=check()
    path=BASE/"acceptance.json"
    if "--record" in sys.argv: driver.sealed(path,data)
    assert data==read(path)
    print("PASS",len(data["controls"]),data["groups"]["open"]["deltaPerSuccess"])
