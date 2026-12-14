"""Recount every trial, retry, serialized transcript and machine/field contract from recorded runs."""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from benchmark import Counts
from compare import wire
from pad_discovery_trials import MODES, OUT, TASKS


def read(path):
    return json.loads(path.read_bytes())


def main():
    count=Counts()
    base=OUT.parent
    release=read(base/"release.json")
    assert len(release["widths"])==64 and len(release["valid"])==20 and len(release["invalid"])==19
    for name in ("debug","gc"):
        d=read(base/(name+".json"))
        assert all(d[k]==release[k] for k in ("engine","valid","invalid","scope"))
    for file,key in (("패드원본.ons","originalRevision"),("패드선수득점.ons","namedCandidate")):
        assert read(base/file)["revision"]==release["scope"][key]
    pad=read(base/"pad-check.json")
    assert pad["cases"]==sum(pad["outcomes"].values())==2048 and pad["hdlSha256"]==sha256((base/"선택신호.v").read_bytes()).hexdigest()
    report={"jobs":0,"casesPerArm":len(TASKS)*2,"models":{},"direct":{},"hardware":pad,
            "inputs":{str(path.relative_to(ROOT)):sha256(path.read_bytes()).hexdigest() for path in
                      (ROOT/"src/bootstrap/bind/형식추론.omni",ROOT/"build/omnis.exe",ROOT/"build/omnis-source-syntax.exe",
                       ROOT/"experiments/ai_view/source_inference.py",ROOT/"experiments/ai_view/function_fields.py",
                       ROOT/"experiments/ai_view/pad_discovery_trials.py",base/"release.json",base/"pad-check.json")}}
    for explicit in (False,True):
        profile="rename-request" if explicit else "preset-name"
        group=OUT/profile if explicit else OUT
        direct=read(group/"direct.json")
        for mode in MODES:
            for row in direct[mode].values():
                assert row["modelCalls"]==0 and row["receipt"]["verified"]
        report["direct"][profile]=direct
        report["models"][profile]={}
        for name in ("qwen2.5-coder-7b","llama3.1-8b"):
            folder=group/name
            config=read(folder/"config.json")
            rows=[json.loads(r) for r in (folder/"tasks.jsonl").read_bytes().splitlines()]
            assert config["runtime"]==report["inputs"][str(Path("build/omnis.exe"))]
            assert len(rows)==16 and {tuple(r["job"]) for r in rows}=={(t,m,s) for t in TASKS for m in MODES for s in (17,29)}
            summary=read(folder/"summary.json")
            for mode in MODES:
                runs=[r for r in rows if r["job"][1]==mode]
                ok=sum(r["success"] for r in runs)
                calls=[a for r in runs for a in r["attempts"]]
                tokens=sum(a["model"]["input"]+a["model"]["output"] for a in calls)
                s=summary[mode]
                assert (s["success"],s["retries"],s["totalModelTokens"])==(ok,len(calls)-len(runs),tokens)
                assert s["modelTokensPerSuccess"]==(tokens/ok if ok else None)
                assert all(count(wire(r["events"]))==r["wire"] for r in runs)
                assert all(r["success"]==r["events"][-1]["receipt"].get("verified",False) for r in runs)
                assert s["wirePerSuccess"]=={k:sum(r["wire"][k] for r in runs)/ok if ok else None for k in count("")}
            report["models"][profile][name]={"modelDigest":config["digest"],"settings":config["options"],"summary":summary}
            if explicit:
                prior=read(OUT/name/"config.json")
                assert all(prior[k]==config[k] for k in ("runtime","options","digest","jobs","views"))
            report["jobs"]+=len(rows)
    (base/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",report["jobs"],"paired jobs and matched verifier receipts")


if __name__=="__main__":
    main()
