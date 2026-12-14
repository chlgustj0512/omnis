"""Observe native ReadFile calls for byte and chunk checksum programs on the same inputs."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import zipfile

from test_file_chunks import ROOT, PRIOR, PROBE, checksum, inputs, sha
from test_channels import call, fn
from test_files import OPEN, entry


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",required=True,type=Path)
    out=cli.parse_args().out
    control=fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[
        OPEN,"var pos type:integer value:0","var sum0 type:integer value:0","var reading type:boolean value:true",
        "loop mode:while test:reading\n@-1 const item value:propagate(file.byte_at(r,pos))"
        "\n@-2 대조 값:item\n@-2-1 경우 패턴:없음\n@-2-1-1 set target:reading value:false"
        "\n@-2-2 경우 패턴:있음(b)\n@-2-2-1 set target:sum0 value:(sum0*31+b)%65521"
        "\n@-2-2-2 set target:pos value:pos+1","return ok(sum0)"])+entry("integer",budget=",4000000")
    report={"sizes":{},"controlSource":control,"repetitions":5}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        work=Path(directory)
        old,old_probe=work/"omnis.exe",work/"omnis-file-probe.exe"
        with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z:
            for path in (old,old_probe):
                path.write_bytes(z.read("build/"+path.name))
        assert sha(old.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
        src,before,after=work/"bytes.omni",work/"before.obc",work/"after.obc"
        src.write_text(control,encoding="utf8")
        exe=ROOT/"build/omnis.exe"
        call(old,"build",src,before)
        call(exe,"build",src,after)
        assert before.read_bytes()==after.read_bytes()
        report["previousRuntime"],report["runtime"]=sha(old.read_bytes()),sha(exe.read_bytes())
        modes=[("previous-byte",old,old_probe,before),("current-byte",exe,PROBE,after),
               ("current-chunk",exe,PROBE,out/"조각전달.obc")]
        for size in (1,4097,8193):
            data=work/"input.bin"
            data.write_bytes(inputs(size))
            wanted=f"성공(성공({checksum(inputs(size))}))"
            metrics={}
            for name,runner,probe,image in modes:
                p=subprocess.run([probe,"real","run",image,"--read-file",data],capture_output=True,check=True,timeout=30)
                audit=json.loads(p.stderr)
                assert p.stdout.decode().strip()==wanted
                assert audit["reads"]==(size+1 if name.endswith("byte") else (size+4095)//4096+1)
                assert audit["acquired"]==audit["closed"]==1 and audit["remaining"]==0
                metrics[name]={"hostAudit":audit,"imageBytes":image.stat().st_size,"ms":[]}
            for rep in range(5):
                for name,runner,_,image in modes[rep%3:]+modes[:rep%3]:
                    start=time.perf_counter_ns()
                    assert call(runner,"run",image,"--read-file",data).decode().strip()==wanted
                    metrics[name]["ms"].append((time.perf_counter_ns()-start)/1e6)
            for m in metrics.values():
                m["medianMs"]=statistics.median(m["ms"])
            report["sizes"][str(size)]={"value":wanted,"modes":metrics}
    (out/"io-comparison.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS: prior and current byte readers, chunk pipeline, 45 timed correct executions.")


if __name__=="__main__":
    main()
