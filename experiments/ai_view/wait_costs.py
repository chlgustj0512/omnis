"""Time capture and lookup together, and verify direct answers without inference."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile

from benchmark import Counts, measure
from compare import wire
from omnis_view import ROOT, EXE
from source_fixture import pin
from test_wait_sites import cases, run
from trace_view import select_events
from wait_trials import CASES, MODES
from wait_view import select_waits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out = parser.parse_args().out
    count = Counts()
    result = {"repetitions":3,"cases":{}}
    sources = cases()
    tool = Path(__file__).with_name("wait_view.py")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work = Path(tmp)
        old = work/"previous.exe"
        with zipfile.ZipFile(ROOT/"output/reference-edit-0.23/trial-runtime.zip") as z:
            old.write_bytes(z.read("build/omnis.exe"))
        for case in CASES:
            folder = work/case
            folder.mkdir()
            source,package = folder/"case.omni",folder/"case.ons"
            source.write_bytes(pin(sources[case],case,0,True).encode())
            run(EXE,"pack",package,source)
            meta = json.loads((out/(case+"-control.json")).read_bytes())
            ticket, wanted = meta["ticket"], meta["wanted"]
            saved = out/(case+".jsonl")
            raw = saved.read_bytes()
            checks = {}
            def operation(mode):
                if mode=="prior":
                    trace = run(old,"trace-tasks",package)
                    packet = {"events":select_events(trace,[ticket]),"source":run(old,"show",package,"--lang","en","--compact").decode()}
                    assert packet==meta["control"]
                    return packet
                trace = run(EXE,"trace-waits",package)
                assert trace==raw
                if mode=="full":
                    return list(map(json.loads,trace.splitlines()))
                return select_waits(io.BytesIO(trace),"ticket",ticket)
            for repeat in range(3):
                for idx in range(len(MODES)):
                    mode = MODES[(repeat+idx)%len(MODES)]
                    packet,stats = measure(lambda:operation(mode))
                    item = checks.setdefault(mode,{"packetTokens":count(wire(packet)),"measurements":[]})
                    item["measurements"].append(stats)
            cmd = [sys.executable,"-X","utf8",str(tool),str(saved),"--ticket",str(ticket),"--facts","--artifact",str(package)]
            times = []
            for i in range(3):
                start = time.perf_counter()
                direct = json.loads(subprocess.run(cmd,capture_output=True,timeout=30,check=True).stdout)
                times.append(1000*(time.perf_counter()-start))
                extracted = {**{k:direct[k] for k in ("outcome","reads","parks")},"path":direct["first"]["path"]}
                assert extracted==wanted and direct["captureSha256"]==hashlib.sha256(raw).hexdigest()
            checks["direct"] = {"answer":direct,"verified":len(times),"savedCaptureLookupMs":times,"modelCalls":0,
                                "requestAndReplyTokens":count(wire([{"command":"wait_facts","ticket":ticket,
                                   "capture":direct["captureSha256"],"artifact":direct["artifactSha256"]},direct]))}
            for mode in MODES:
                checks[mode]["medianMs"] = statistics.median(x["wall_ms"] for x in checks[mode]["measurements"])
            result["cases"][case] = checks
    (out/"costs.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(result["cases"]),"matched capture costs and 21 direct answers.")


if __name__=="__main__":
    main()
