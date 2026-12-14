"""Audit the before/after field lookup, paired transcripts, controls and actual checked edit."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from source_fixture import pin
from test_source_inference import ROOT, EXE, ENGINE, inspect, native
from benchmark import Counts
from binding_table import field_usage
from compare import wire
from fixed_lookup_trials import CASES, MODES, OUT


def read(path):
    return json.loads(path.read_bytes())


def main():
    count=Counts()
    file=Path("examples/numbers/점수위치.omni")
    before=read(OUT/"before.json")["selection"]
    view,code=inspect([file],"3-3-1-1")
    after=field_usage(view,1)
    assert code==0 and before["review"]==after["review"]==sha256(file.read_bytes()).hexdigest()
    assert before["selection"]["state"]=="requires-type" and before["count"]["state"]=="unknown"
    assert after["selection"]["declaration"]["path"]=="1-1" and after["count"]["known"]==1
    assert before["selection"]["range"]==after["selection"]["range"]
    assert inspect([file],"3-3-1-1",expression_reader=True)==(view,code)
    report={"engine":sha256(ENGINE.read_bytes()).hexdigest(),"sample":{
        "after":after,"responseTokens":{"before":count(wire(before)),"after":count(wire(after))}}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        src=Path(temp)/"점수위치.omni"
        src.write_bytes(pin(file.read_text(encoding="utf8"),"fixed-index-edit",0,True).encode())
        v,code=inspect([src],"3-3-1-1")
        assert code==0
        target=field_usage(v,1)["selection"]["declaration"]
        assert target["path"]=="1-1"
        pkg=src.with_suffix(".ons")
        candidate=Path(temp)/"선수득점.ons"
        image=src.with_suffix(".obc")
        native([EXE,"pack",pkg,src])
        old=read(pkg)
        native([EXE,"patch",pkg,old["revision"],candidate,target["id"],"name","득점"])
        changed=read(candidate)
        a,b=({n["id"]:n for n in x["nodes"]} for x in (old,changed))
        assert old["packageId"]==changed["packageId"] and a.keys()==b.keys()
        assert [k for k in a if a[k]!=b[k]]==[target["id"]]
        assert b[target["id"]]["attributes"]["name"]=="득점"
        native([EXE,"build",candidate,image])
        for entry,want in read(OUT/"release.json")["paths"].items():
            assert [native([EXE,"run",p,entry]).decode().strip() for p in (pkg,candidate,image)]==want
        (OUT/candidate.name).write_bytes(candidate.read_bytes())
        report["edit"]={"ids":len(a),"target":target,"revision":changed["revision"],
                        "sha256":sha256(candidate.read_bytes()).hexdigest()}
    original=read(ROOT/"output/binding-view-0.23/controls/comparison.json")
    fresh=read(ROOT/"build/fixed-inference-controls/comparison.json")
    assert original["cases"].keys()==fresh["cases"].keys() and original["sha256_exe"]==fresh["sha256_exe"]
    for key,case in fresh["cases"].items():
        assert original["cases"][key]["views"]==case["views"]
        for v in case["views"].values():
            if v:
                assert count(v["text"])==v["tokens"]
    report["controls"]={"matched":list(fresh["cases"]),"97FunctionTokens":{
        k:v["tokens"] for k,v in fresh["cases"]["97-functions"]["views"].items() if v}}
    for case in read(OUT/"lookup-costs.json").values():
        for mode in ("omnis-query","python-query"):
            d=case[mode]["direct"]
            assert d["tokens"]==count(wire(d["wire"])) and d["wire"][-1]["response"]["verified"]
    report["models"]={}
    for model in ("qwen2.5-coder-7b","llama3.1-8b"):
        folder=OUT/model
        config=read(folder/"config.json")
        rows=[json.loads(line) for line in (folder/"tasks.jsonl").read_bytes().splitlines()]
        assert len(rows)==24 and {tuple(r["job"]) for r in rows}=={
            (case,mode,seed) for case in CASES for mode in MODES for seed in (17,29)}
        assert config["runtime"]==sha256(EXE.read_bytes()).hexdigest()
        summary=read(folder/"summary.json")
        for mode in MODES:
            group=[r for r in rows if r["job"][1]==mode]
            ok=sum(r["success"] for r in group)
            attempts=[a for r in group for a in r["attempts"]]
            tokens=sum(a["model"]["input"]+a["model"]["output"] for a in attempts)
            s=summary[mode]
            assert (s["success"],s["retries"],s["totalModelTokens"])==(ok,len(attempts)-len(group),tokens)
            assert s["modelTokensPerSuccess"]==(tokens/ok if ok else None)
            for r in group:
                assert r["wire"]==count(wire(r["events"])) and r["success"]==r["attempts"][-1]["verified"]
        report["models"][model]={"modelDigest":config["digest"],"settings":config["options"],"summary":summary}
    (OUT/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS original controls, sample before/after and execution, 48 new paired jobs")


if __name__=="__main__":
    main()
