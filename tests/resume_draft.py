"""Resume only the undelivered first turn. Preserve the metering failure as a separate receipt."""
from pathlib import Path
from time import perf_counter
from hashlib import sha256
from tempfile import TemporaryDirectory
import sys
import trial_draft as t

PLAN=t.BASE/"continuation.json"
LOAD=t.BASE/"resume-load.json"
FAILED=t.BASE/"interrupted-111-0"

def verify():
    cfg,projects,cases,overlap=t.inspect()
    assert t.read(t.OUT/"overlap.json")==overlap
    assert t.digest(t.SUITE)=="ccab0f82494f4b2794b2ac10c7a4346c497de3e9327566ce21290b5e4ff150b1"
    def prefix(path,n):return sha256(b"".join(path.read_bytes().splitlines(keepends=True)[:n])).hexdigest()
    assert prefix(t.LOG,111)=="5370ca28d2da23f62a2961f6ddbf8d3c58e66c28a40ef21b0f2d82940f403a52"
    assert prefix(t.RESPONSES,289)=="9388a9a880f3a8dd1db3678aeaa657a7f28e25ae5765093334dde9832093b8aa"
    schedule=list(t.schedule(cfg,cases))
    assert schedule[111]==(91,20,"focus") and cases[20]["group"]=="ask"
    prior=t.lines(t.LOG)[:111]
    assert [(r["seed"],r["project"],r["arm"]) for r in prior]==schedule[:111]
    assert sum(len(r["turns"]) for r in prior)==289
    assert t.digest(FAILED/"planned.json")==t.digest(FAILED/"dispatch.json")=="9b86cb3e20948b92ecc21d0d59c17dd767d3418c8a0bffae5c4c3e190570b847"
    assert t.digest(FAILED/"failure.json")=="412f6a2cf43b74cc09e268b4e29635921cf2b89ab9aa12ff54378cbe47c0933a"
    issue=t.read(FAILED/"failure.json")
    assert issue["sent"] and issue["tokenCost"]=="unknown"
    receipt=dict(case=21,group="ask",seed=91,arm="focus",turn=0,delivered=False,
        modelDispatches=1,toolCalls=0,reason="missing prompt_eval_count",input=None,output=None,
        incompleteTime=True,firstAttempts=111,firstReplies=289,original=issue,protocol=t.digest(t.LOCK),
        source=t.digest(Path(__file__)),request=t.read(FAILED/"dispatch.json"))
    if not PLAN.exists():
        assert len(t.lines(t.LOG))==111 and len(t.lines(t.RESPONSES))==289 and not LOAD.exists()
        t.seal(PLAN,receipt)
    assert t.read(PLAN)==receipt
    if LOAD.exists():assert t.read(LOAD)["model"]==cfg["hash"]
    if len(t.lines(t.LOG))==128:
        assert LOAD.exists() and t.read(t.BASE/"usage/111-0/dispatch.json")==receipt["request"]
    return cfg,projects,cases,schedule

def resume():
    cfg,projects,cases,schedule=verify()
    assert not LOAD.exists() and len(t.lines(t.LOG))==111 and len(t.lines(t.RESPONSES))==289
    suite=t.digest(t.SUITE)
    with t.on_host(),t.old.driver.old.server() as tags:
        assert tags[t.MODEL]==cfg["hash"]
        start=perf_counter()
        t.old.driver.model_trials.api("/api/generate",dict(model=t.MODEL,prompt="",stream=False,
                                 keep_alive="10m",options=cfg["options"]))
        t.seal(LOAD,dict(model=tags[t.MODEL],ms=round(1000*(perf_counter()-start),3)))
        for k,(seed,i,arm) in enumerate(schedule[111:],111):
            def fetch(messages,fmt,j):
                if j==0:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert fmt==cfg["split"] and j<cfg["turns"]
                payload=t.meter.payload(t.MODEL,fmt,messages,seed)
                if k==111 and j==0:assert sha256(payload).hexdigest()==t.read(PLAN)["request"]["requestHash"]
                raw=t.meter.capture(t.BASE/"usage"/f"{k:02d}-{j}",messages,seed,t.MODEL,fmt)
                t.old.run.append(t.RESPONSES,dict(seed=seed,project=i,arm=arm,turn=j,suite=suite,
                                  messages=list(messages),schema=fmt,reply=raw))
                assert 0<raw["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert raw["requestHash"]==sha256(payload).hexdigest() and raw["requestBytes"]==len(payload)
                return raw
            with TemporaryDirectory(dir=t.ROOT/"tmp") as d:
                row=t.execute(t.BASE/str(i%16),Path(d),projects[i],cases[i],arm,fetch)
            row.update(seed=seed,project=i,reason=cases[i]["reason"],suite=suite)
            t.old.run.append(t.LOG,row)
            print(k+1,seed,i+1,arm,row["status"],row["verdict"]["complete"],flush=True)
    verify()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if sys.argv[1:]==["--resume"]:resume()
    else:verify()
