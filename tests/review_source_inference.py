"""Measure the same field lookup with and without the new type pass on growing lists."""
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

from test_source_inference import EXE, ROOT, ROW, SourceIndex, facts, match, native
from benchmark import measure


def main():
    report = {"scope":"syntax facts, name lookup and optional type inference in one prepared source snapshot",
              "modelCalls":0,"sizes":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        path=Path(tmp)/"roster.omni"
        for size in (2,32,97):
            elements=[f"R(score:{n})" for n in range(1,size+1)]
            def write(items):
                path.write_bytes(match("["+",".join(items)+f"][{size}]").encode())
            write(elements)
            assert int(native([EXE,"run",path]))==size
            def lookup(infer):
                index=SourceIndex(facts([path]),[path])
                stmt=index.path[0,ROW].number
                member,=[u for u in index.uses[stmt] if u.role=="field"]
                answer=index.resolve([stmt],infer=infer)[member.key]
                return answer["state"],index.nodes[answer["node"]].path if answer["node"] else None
            samples={"before":[],"after":[]}
            for order in ((False,True),(True,False),(False,True)):
                for infer in order:
                    result,sample=measure(lambda:lookup(infer))
                    assert result==(("found","2-1") if infer else ("requires-type",None))
                    samples["after" if infer else "before"].append(sample)
            write([*elements[:-1],"S(score:1)"])
            assert lookup(True)==("E_TYPE",None)
            seed=subprocess.run([EXE,"check",path],capture_output=True)
            assert seed.returncode==2 and b"E_TYPE" in seed.stderr
            report["sizes"][size]={"expectedOutput":size,"mixedLast":"E_TYPE","samples":samples,
                "medianMs":{k:round(median(s["wall_ms"] for s in v),1) for k,v in samples.items()},
                "medianPeakSampleMiB":{k:round(median(s["sampled_process_tree_rss_max"] for s in v)/2**20,1)
                                       for k,v in samples.items()}}
            print(size,report["sizes"][size]["medianMs"],flush=True)
    dest=ROOT/"output/source-inference-0.23/costs.json"
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
