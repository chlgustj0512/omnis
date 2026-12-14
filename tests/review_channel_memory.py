"""Measure the same endpoint-lifetime workload with strong and weak owner lists."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import tempfile

from test_channels import ROOT, fn


def workload(count, close):
    scope=f"loop mode:times count:{count}\n@-1 const rx value:propagate(channel.open<boolean>())"
    scope+="\n@-2 const ready value:propagate(channel.arm(rx))"
    if close:
        scope+="\n@-3 const ended value:propagate(channel.close(rx))"
    return fn(1,"main",[],"result<integer,channel.error>",[scope,f"return ok({count})"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    probes={label:ROOT/f"build/omnis-bench-channel-{label}.exe" for label in ("retained","weak")}
    evidence={"mode":"same 0.23 development channel implementation before/after weak owner lists, forced GC at instruction boundaries",
              "probes":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in probes.items()},"cases":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        source=Path(tmp)/"work.omni"
        for n in (16,128,512):
            for close in (False,True):
                source.write_text(workload(n,close),encoding="utf8")
                results={label:[] for label in probes}
                for rep in range(5):
                    for name in (list(probes) if rep%2==0 else list(reversed(probes))):
                        proc=subprocess.run([probes[name],source,"main","--ir"],capture_output=True,check=True,timeout=45)
                        row=json.loads(proc.stdout)
                        assert row["value"]==f"성공({n})" and row["gc_cycles"]>n
                        results[name].append(row)
                medians={k:{m:statistics.median(row[m] for row in rows)
                           for m in ("gc_eval_peak","eval_ms","peak_working_set")} for k,rows in results.items()}
                evidence["cases"][f"{n}-"+("closed" if close else "dropped")]={"medians":medians,"samples":results}
        small=evidence["cases"]["16-dropped"]["medians"]
        large=evidence["cases"]["512-dropped"]["medians"]
        assert large["weak"]["gc_eval_peak"]<large["retained"]["gc_eval_peak"]
        assert large["weak"]["gc_eval_peak"]==small["weak"]["gc_eval_peak"]
    args.out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print("512 discarded endpoint pairs:",large)


if __name__=="__main__":
    main()
