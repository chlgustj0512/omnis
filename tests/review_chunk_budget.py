"""Compare four runtime configurations on identical bytecode and input bytes."""
import argparse
import json
from pathlib import Path
import statistics
import tempfile
import time
import zipfile

from test_chunk_budget import PRIOR
from test_file_chunks import ROOT, call, checksum, inputs, sha


def compare(work):
    old=work/"previous.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    before=sha(old.read_bytes())
    assert before==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    new=ROOT/"build/omnis.exe"
    image=PRIOR/"조각전달.obc"
    modes=[("previous-default",old,[]),("current-default",new,[]),
           ("current-one",new,["--chunk-bytes","4144"]),("current-two",new,["--chunk-bytes","8288"])]
    report={"previousRuntime":before,"runtime":sha(new.read_bytes()),"imageSha256":sha(image.read_bytes()),
            "imageBytes":image.stat().st_size,"sizes":{}}
    for n in (1,4097,8193):
        data=work/"input.bin"
        content=inputs(n)
        data.write_bytes(content)
        expected=f"성공(성공({checksum(content)}))"
        raw_before=None
        rows={}
        args=[image,"--read-file",data]
        for mode,exe,extra in modes:
            raw=call(exe,"trace-tasks",*args,*extra)
            if mode=="previous-default":
                raw_before=raw
            if mode=="current-default":
                assert raw==raw_before
            events=list(map(json.loads,raw.splitlines()))
            assert events[-1]["value"]==expected
            chunks=[e for e in events if e["event"]=="file-read-chunk"]
            assert sum(e["bytes"] for e in chunks)==n and chunks[-1]["state"]=="end"
            rows[mode]={"ms":[],"reads":len(chunks),"chunkPeakBytes":events[-1].get("chunkPeakBytes"),
                        "chunkParks":events[-1].get("chunkParks")}
        for attempt in range(5):
            shift=attempt%len(modes)
            for mode,exe,extra in modes[shift:]+modes[:shift]:
                start=time.perf_counter_ns()
                stdout=call(exe,"run",*args,*extra)
                elapsed=(time.perf_counter_ns()-start)/1e6
                assert stdout.decode("utf8").strip()==expected
                rows[mode]["ms"].append(elapsed)
        for metric in rows.values():
            metric["medianMs"]=statistics.median(metric["ms"])
        report["sizes"][str(n)]={"expected":expected,"modes":rows}
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=compare(Path(folder))
    (out/"timing.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print("Verified 60 timed runs against independent checksums and matching default traces.")
