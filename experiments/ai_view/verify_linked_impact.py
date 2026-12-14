"""Recheck the raw answers and compare stored formats with the previous seed."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from omnis_view import ROOT, EXE


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compatibility():
    archive=ROOT/"output/ai-discovery-0.23/named"
    pkg=ROOT/"examples/modules/점수.ons"
    lock=ROOT/"examples/imports/점수.lock"
    src=ROOT/"examples/imports/시작.omni"
    field="16661a6f-438b-434e-9f2e-643acab0b65e"
    def run(exe,*args):
        return subprocess.run([exe,*args],capture_output=True,check=True,timeout=30).stdout
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        work=Path(directory)
        old=work/"previous.exe"
        with zipfile.ZipFile(archive/"trial-runtime.zip") as frozen:
            old.write_bytes(frozen.read("build/omnis.exe"))
        assert sha(old.read_bytes())==read(archive/"config.json")["executable_sha256"]
        hashes={}
        for cmd in (["impact",pkg,field],["find",pkg,"--name","점수"],["exports",pkg,"--ids"],
                    ["show-linked",lock,src,pkg,"--lang","both","--compact"]):
            original=run(old,*cmd)
            assert original==run(EXE,*cmd)
            hashes[cmd[0]]=sha(original)
        bins=[]
        for i,exe in enumerate((old,EXE)):
            text,restored,image=(work/(str(i)+suffix) for suffix in (".omni",".ons",".obc"))
            run(exe,"unpack",pkg,text)
            run(exe,"pack",restored,text)
            assert restored.read_bytes()==pkg.read_bytes()
            run(exe,"link",image,lock,src,pkg)
            for reader in (old,EXE):
                assert run(reader,"run",image).strip()==b"12"
                run(reader,"verify-link",image,lock,src,pkg)
            bins.append(image.read_bytes())
        assert bins[0]==bins[1]
        return {"previous_exe":sha(old.read_bytes()),"current_exe":sha(EXE.read_bytes()),
                "same_stdout_sha256":hashes,"same_ons":sha(pkg.read_bytes()),"same_obc":sha(bins[0]),
                "cross_verified_and_ran":4,"execution_output":"12"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    out=p.parse_args().out
    config=read(out/"config.json")
    assert config["exe_sha256"]==sha(EXE.read_bytes())
    assert config["script_sha256"]==sha(Path(__file__).with_name("linked_impact_trials.py").read_bytes())
    checks=compatibility()
    old=read(ROOT/"output/ai-selected-0.23/comparison.json")
    new=read(out/"controls/comparison.json")
    assert old["cases"].keys()==new["cases"].keys() and new["sha256_exe"]==config["exe_sha256"]
    for k,v in old["cases"].items():
        assert v["views"]==new["cases"][k]["views"]
    checks["unchanged_text_bytes_and_three_token_counts"]=sum(len(c["views"]) for c in old["cases"].values())
    corpus=read(out/"cases.json")
    records=[json.loads(line) for line in (out/"trials.jsonl").read_bytes().splitlines()]
    keys={(r["case"],r["seed"],r["mode"]) for r in records}
    assert len(records)==len(keys) and keys=={(k,s,m) for k in corpus for s in config["seeds"] for m in ("linked","consumer")}
    summary=read(out/"summary.json")
    for mode,stats in summary.items():
        tokens=passed=attempts=0
        for row in (r for r in records if r["mode"]==mode):
            expected=corpus[row["case"]]["answer"]
            for attempt in row["attempts"]:
                reply=json.loads(attempt["reply"])
                ok=reply.keys()==expected.keys() and all(sorted(reply[k])==sorted(v) for k,v in expected.items())
                assert ok==attempt["verified"]
                tokens+=attempt["prompt"]+attempt["generated"]
                attempts+=1
            assert ok==row["success"]
            passed+=ok
        assert (passed,tokens,attempts-stats["runs"])==(stats["passed"],stats["model_tokens"],stats["retries"])
        assert stats["model_tokens_per_success"]==(tokens/passed if passed else None)
    checks["regraded_trials"]=len(records)
    checks["regraded_attempts"]=sum(len(r["attempts"]) for r in records)
    regression=read(out/"regressions.json")
    assert regression["executables"]["omnis.exe"]==config["exe_sha256"]
    assert regression["commands"] and all(v["exit"]==0 for v in regression["commands"].values())
    checks["regression_commands"]=len(regression["commands"])
    stress=read(out/"stress.json")
    assert stress["commands"] and all(v["exit"]==0 for v in stress["commands"].values())
    assert stress["executables"]["omnis.exe"]==config["exe_sha256"]
    checks["stress_commands"]=len(stress["commands"])
    inputs=["cases.json","config.json","trials.jsonl","summary.json","regressions.json","stress.json","controls/comparison.json"]
    checks["evidence_sha256"]={k:sha((out/k).read_bytes()) for k in inputs}
    (out/"verification.json").write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"{len(keys)} trials, {checks['regression_commands']} regression commands, previous and current snapshots verified")


if __name__=="__main__":
    main()
