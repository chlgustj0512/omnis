"""Compare seed/bytecode size, checked queries, and executable compatibility on fixed packages."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
import time
import zipfile

from test_value_flow import PREVIOUS,ROOT
from benchmark import Counts


def run(exe,*args):
    p=subprocess.run([exe,*args],capture_output=True,check=True,timeout=45)
    return p.stdout


def sample(out):
    current=ROOT/"build/omnis.exe"
    counts=Counts()
    views=json.loads((out/"scope-views.json").read_bytes())["views"]
    archive=json.loads((PREVIOUS/"manifest.json").read_bytes())
    reports={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        previous=work/"prior.exe"
        with zipfile.ZipFile(PREVIOUS/"trial-runtime.zip") as z: previous.write_bytes(z.read("build/omnis.exe"))
        assert hashlib.sha256(previous.read_bytes()).hexdigest()==archive["executable"]
        for name in ("shared","caller","variable","scale"):
            package=out/(name+".ons")
            selected=views[name+"/omnis/full"]["response"]["endRow"]
            compact=run(current,"show",package,"--compact")
            assert compact==run(previous,"show",package,"--compact")
            raw=run(current,"value-flow",package,"--file-offset",selected)
            graph=json.loads(raw)
            assert graph["revision"]==json.loads(package.read_bytes())["revision"]
            clocks={}
            outputs={}
            inputs=[PREVIOUS/"본문.bin",PREVIOUS/"색인.bin"] if name!="scale" else [PREVIOUS/"색인.bin"]
            options=[v for path in inputs for v in ("--read-file",path)]
            jobs=[]
            for engine,exe in (("previous",previous),("current",current)):
                for action in ("check","build","run"):
                    key=f"{engine}/{action}"
                    clocks[key]=[]
                    for i in range(5):
                        target=work/f"{name}-{engine}-{i}.obc"
                        args=("build",package,target) if action=="build" else (action,package,*options) if action=="run" else (action,package)
                        jobs.append((key,exe,args,target if action=="build" else None))
            random.Random(17).shuffle(jobs)
            for key,exe,args,target in jobs:
                start=time.perf_counter_ns()
                output=run(exe,*args)
                clocks[key].append((time.perf_counter_ns()-start)/1e6)
                if target is not None:
                    output=target.read_bytes()
                action=key.split("/")[1]
                assert outputs.setdefault(action,output)==output
            reports[name]={"packageBytes":package.stat().st_size,"compactBytes":len(compact),"imageBytes":len(outputs["build"]),
                "imageSha256":hashlib.sha256(outputs["build"]).hexdigest(),
                "runValue":outputs["run"].decode().strip(),"bindings":len(graph["bindings"]),
                "rawNativeViewTokens":counts(raw.decode().strip()),"millisecondsIncludingStartup":clocks}
        return {"seedBytes":{"previous":previous.stat().st_size,"current":current.stat().st_size},"fixtures":reports}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    out=p.parse_args().out
    report=sample(out)
    (out/"native-costs.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print("Verified 4 byte-identical images and 120 timed check/build/run invocations.")
