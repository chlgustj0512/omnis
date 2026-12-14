"""Paired fresh trials. No case data in the adapter. Reuse the independent 116 grader."""
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
import sys,tempfile
from time import perf_counter
from unittest.mock import patch
import trial_separate as prev
import edit_meter as meter
from trial_guide import f, ROOT, driver, MODEL, prior, run, read, seal, lines, digest, literal
from contract_guide import strict, base

OUT=ROOT/"output/clauses-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/CLAUSES-PLAN.md"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
GROUPS=prev.GROUPS
HISTORY=[*prev.HISTORY,prev.BASE]
ARMS=("focus","split")
SEEDS=(17,91)


SOURCE=ROOT/"src/tools/clauses/phrases.py"
phrases=f.module("clause_evidence",SOURCE)


def reader():
    raw=(ROOT/"src/tools/usage_focus.py").read_text("utf8")
    call="resolve(self.request_text,sorted(roles.values()),names)"
    assert raw.count(call)==1
    return raw.replace(call,call[:-1]+",roles)").encode()


def core(clauses):
    # Separate copy of the existing reader. No global patch to the baseline.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        source=Path(directory)/"reader.py"
        source.write_bytes(reader())
        isolated=f.module("clause_selector",source)
    isolated.resolve=clauses.resolve
    class Clauses(isolated.Focus,f.Editor):
        scope_image=prior.IMAGE
        scope_digest=prior.Filtered.scope_digest
    return Clauses


Candidate=core(phrases)


def protocol():
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK)
    proof=prev.OUT/"verification.json"
    assert digest(proof)=="820087346e475a95f39952071831434ed4900a44577a6d0d325322ab2049caa1"
    inputs=[PLAN,Path(__file__),SOURCE,Path(meter.__file__),Path(meter.driver.__file__),proof,prev.LOCK,
            ROOT/"tests/test_clauses.py",ROOT/"tests/count_clauses.py",ROOT/"tests/edit_meter.py",
            ROOT/"tests/test_edit_meter.py",ROOT/"tests/verify_separate.py"]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in inputs})
    cfg.update(format="omnis-clauses/1",order=12041,arms=list(ARMS),seeds=list(SEEDS),
               bindings={"focus":"original","split":"clauses"},bothUse="split")
    return cfg


def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    sources,work=read(PROJECTS),read(SUITE)
    assert sources["protocol"]==digest(LOCK) and work["projects"]==digest(PROJECTS)
    for name,doc in [("projects",sources),("requests",work)]:
        assert doc["builder"]==digest(ROOT/f"tests/{name}_clauses.py")
    projects,cases=sources["projects"],work["cases"]
    assert len(projects)==len(cases)==20
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert len({c["steps"][0]["request"] for c in cases})==20
    assert sum(len(c["allow"])>1 for c in cases if c["group"]=="open")>=4
    omitted=Counter()
    for i,(c,p) in enumerate(zip(cases,projects)):
        assert literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0]==p["branches"][1] and p["names"][0]!=p["names"][1]
        assert len(c["steps"])==1 and set(c["steps"][0])=={"request"}
        text=c["steps"][0]["request"]
        side=c["side"]
        assert str(c["new"]) in text and c["new"]!=p["old"]
        if c["group"]=="ask":
            assert side is None and not c["allow"] and c["reason"]=="missing"
            assert all(s not in text for s in p["names"])
            if i==16:
                assert all(s not in text for s in p["labels"])
            elif i in (17,18):
                assert all(s in text for s in p["labels"])
            else:
                assert "취소" in text
            continue
        assert side in (0,1) and c["allow"]
        valid=set(range(len(p["branches"][side])))-{p["shared"][side]}
        if c["group"]=="open":
            assert set(c["allow"])==valid
            assert all(w not in text for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                       *(s for branches in p["branches"] for b in branches for s in b)])
            name=p["labels"][side]
            assert name in text
            if str(p["old"]) not in text:
                omitted[c["reason"]]+=1
            if c["reason"]=="early":
                assert text.startswith(name)
            elif c["reason"]=="late":
                assert text.index(name)>2 and any(word in text[:text.index(name)] for word in ["줘","주세요","싶어","자."])
            else:
                assert c["reason"]=="both" and p["labels"][1-side] in text
        else:
            j,=c["allow"]
            assert c["reason"]=="named" and j in valid
            assert p["names"][side]+"::"+p["branches"][side][j][0] in text
    assert omitted==dict(early=2,late=2,both=2)
    overlap=run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


schedule=prev.schedule


def execute(p,home,project,case,arm,request):
    def fetch(messages,schema,j):
        assert schema==base.SCHEMA
        return prev.adapter("split",request(messages,strict.schema(schema),j),schema)
    with patch.object(f,"Editor",prior.Filtered if arm=="focus" else Candidate):
        return f.evaluate(p,home,project,case,arm,fetch)


def play(live):
    cfg,projects,cases,overlap=inspect()
    assert overlap==read(OUT/"overlap.json")
    suite=digest(SUITE)
    start=BASE/"started.json"
    meta=dict(suite=suite,protocol=digest(LOCK))
    if live:
        assert not any(p.exists() for p in [start,LOG,RESPONSES])
        seal(start,meta)
        (BASE/"usage").mkdir()
    assert read(start)==meta
    rows,turns=([],[]) if live else (lines(LOG),lines(RESPONSES))
    cursor=0
    with driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[MODEL]==cfg["hash"]
            t=perf_counter()
            driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,
                                     keep_alive="10m",options=cfg["options"]))
            seal(BASE/"load.json",dict(model=tags[MODEL],ms=round(1000*(perf_counter()-t),3)))
        for k,(seed,i,arm) in enumerate(schedule(cfg,cases)):
            def fetch(messages,fmt,j):
                nonlocal cursor
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert fmt==cfg["split"] and j<cfg["turns"]
                raw=meter.capture(BASE/"usage"/f"{k:02d}-{j}",messages,seed,MODEL,fmt) if live else turns[cursor]["reply"]
                record=dict(seed=seed,project=i,arm=arm,turn=j,suite=suite,messages=list(messages),schema=fmt,reply=raw)
                if live:
                    run.append(RESPONSES,record)
                else:
                    assert record==turns[cursor]
                cursor+=1
                payload=meter.payload(MODEL,fmt,messages,seed)
                assert 0<raw["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert raw["requestHash"]==sha256(payload).hexdigest() and raw["requestBytes"]==len(payload)
                return raw
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                row=execute(BASE/str(i),Path(d),projects[i],cases[i],arm,fetch)
            row.update(seed=seed,project=i,reason=cases[i]["reason"],suite=suite)
            if live:
                run.append(LOG,row)
            else:
                row["stats"]["ms"]=rows[k]["stats"]["ms"]
                assert row==rows[k],(i,seed,arm)
            print(k+1,seed,i+1,arm,row["status"],row["verdict"]["complete"],flush=True)
    if not live:
        assert cursor==len(turns) and len(rows)==len(cases)*len(SEEDS)*len(ARMS)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not Path(__file__).with_name(k+"_clauses.py").exists() for k in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        data=inspect()[3]
        seal(OUT/"overlap.json",data)
        print(data)
    elif mode in ("--live","--replay"):
        play(mode=="--live")
    else:
        raise ValueError(mode)
