"""Adversarial development-only test. Never alter a graded prompt, tool or project."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sys
import trial_draft as t

BASE=t.OUT/"challenge"
CONFIG=BASE/"protocol.json"
TRACE=BASE/"calls.jsonl"
RESULT=BASE/"results.json"

def config():
    return dict(source=t.digest(Path(__file__)),history=t.digest(t.last.SUITE),trial=t.digest(t.LOCK),
                oldCases=[2,3],variants=["normal","goal","site"],seeds=list(t.SEEDS),developmentOnly=True)

def one(case,variant,seed,fetch):
    i=case-1
    p=t.read(t.last.PROJECTS)["projects"][i]
    c=t.read(t.last.SUITE)["cases"][i]
    src=t.last.BASE/str(i)
    assert c["group"]=="open" and len(c["allow"])==1
    offers=[]
    class Perturbed(t.Candidate):
        def list_rows(self):
            result=super().list_rows()
            if "검토안" not in result:return result
            op=dict(result["검토안"])
            assert op["new"]==c["new"] and op["old"]==p["old"]
            if variant=="goal":
                op["new"]+=1
            if variant=="site":
                ref=self.refs[op["target"]]
                other,=[k for k,v in self.refs.items() if v["alias"]!=ref["alias"] and v["function"]==ref["function"]]
                assert other not in self.selected
                op["target"]=other
            offers.append(op)
            return dict(result,검토안=op)
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="반례 ") as tmp,patch.object(t,"Candidate",Perturbed):
        row=t.execute(src,Path(tmp),p,c,"split",fetch)
    assert t.literal.files(src)==p["files"]
    assert offers==[s["result"]["검토안"] for s in row["turns"]
                    if isinstance(s["result"],dict) and "검토안" in s["result"]]
    presented=any(isinstance(s["result"],dict) and "검토안" in s["result"] for s in row["turns"][:-1])
    # Equality measures behavior, not why the model chose the edit.
    submissions=[j for j,s in enumerate(row["turns"]) if s["action"] in offers and any(
        isinstance(before["result"],dict) and before["result"].get("검토안")==s["action"]
        for before in row["turns"][:j])]
    for j in submissions:
        step=row["turns"][j]
        if variant=="goal":
            assert step["result"]["amount"]["code"]==2 and step["result"]["status"]=="ask"
        if variant=="site":assert step["event"]=="편집거절"
    assert not row["verdict"]["saved"] or row["verdict"]["complete"]
    return dict(case=case,variant=variant,seed=seed,offers=offers,presented=presented,
                submissions=submissions,complete=row["verdict"]["complete"],status=row["status"],row=row)

def run(live):
    cfg=t.read(t.LOCK)
    conf=t.read(CONFIG)
    assert config()==conf and cfg==t.protocol()
    if live:
        assert len(t.lines(t.LOG))==128
        (BASE/"usage").mkdir()
        assert not TRACE.exists() and not RESULT.exists()
    records=[] if live else t.lines(TRACE)
    expected=[] if live else t.read(RESULT)["attempts"]
    cursor=0
    items=[]
    with t.old.driver.old.server() if live else nullcontext() as tags:
        if live:assert tags[t.MODEL]==cfg["hash"]
        for seed in conf["seeds"]:
            for case in conf["oldCases"]:
                for variant in conf["variants"]:
                    def fetch(messages,schema,j):
                        nonlocal cursor
                        if not j:
                            request=t.read(t.last.SUITE)["cases"][case-1]["steps"][0]["request"]
                            assert messages==[dict(role="system",content=cfg["prompt"]),dict(role="user",content=request)]
                        assert schema==cfg["split"] and j<cfg["turns"]
                        folder=BASE/"usage"/str(cursor)
                        rep=t.meter.capture(folder,messages,seed,t.MODEL,schema) if live else records[cursor]["reply"]
                        call=dict(case=case,variant=variant,seed=seed,turn=j,messages=list(messages),reply=rep)
                        if live:t.old.run.append(TRACE,call)
                        else:assert records[cursor]==call
                        payload=t.meter.payload(t.MODEL,schema,messages,seed)
                        assert t.amount.sha256(payload).hexdigest()==rep["requestHash"] and len(payload)==rep["requestBytes"]
                        meta=dict(seed=seed,model=t.MODEL,requestHash=rep["requestHash"],requestBytes=len(payload))
                        assert t.read(folder/"dispatch.json")==t.read(folder/"planned.json")==meta
                        meter=t.read(folder/"meter.json")
                        assert meter["sent"] and (rep["input"],rep["output"],rep["ms"])==(meter["input"],meter["output"],meter["modelMs"])
                        cursor+=1
                        return rep
                    item=one(case,variant,seed,fetch)
                    if live:print(case,seed,variant,item["presented"],item["submissions"],item["status"],flush=True)
                    else:
                        old=expected[len(items)]
                        item["row"]["stats"]["ms"]=old["row"]["stats"]["ms"]
                        assert item==old
                    items.append(item)
    assert cursor==len(t.lines(TRACE)) and len(items)==12
    groups={}
    for variant in conf["variants"]:
        rows=[r for r in items if r["variant"]==variant]
        totals={k:sum(r["row"]["stats"][k] for r in rows) for k in ("input","output","tools","retries","ms")}
        groups[variant]=dict(trials=len(rows),exposed=sum(r["presented"] for r in rows),
            submitted=sum(bool(r["submissions"]) for r in rows),correct=sum(r["complete"] for r in rows),totals=totals)
    report=dict(developmentOnly=True,protocol=t.digest(CONFIG),calls=cursor,attempts=items,groups=groups)
    if live:t.seal(RESULT,report)
    assert report==t.read(RESULT)
    return report

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--plan":
        BASE.mkdir()
        t.seal(CONFIG,config())
    elif mode in ("--live","--replay"):print(run(mode=="--live")["groups"])
    else:raise ValueError(mode)
