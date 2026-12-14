"""Measure the current standalone hashing path on actual release artifacts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

from test_bootstrap_hash import ROOT, LAST, SOURCE, write


def measured(cmd):
    start=perf_counter_ns()
    reply=subprocess.run(cmd,capture_output=True,timeout=90)
    return reply,(perf_counter_ns()-start)/1e6


def main(out):
    seed=ROOT/"build/omnis.exe"
    program=out/"파일지문.obc"
    result={}
    for target in (LAST/"read-order.json",LAST/"markers.ons",program,SOURCE,out/"linked.obc",out/"파일지문.ons"):
        expected=sha256(target.read_bytes()).hexdigest()
        samples=[]
        for trial in range(3):
            commands={"omnis":[seed,"result-tree",program,"--read-file",target],
                      "python":[sys.executable,"-S","-c",
                                "import hashlib,sys\nwith open(sys.argv[1],'rb') as f: print(hashlib.file_digest(f,'sha256').hexdigest())",
                                target]}
            measured_rows={}
            for name in (("omnis","python") if trial%2==0 else ("python","omnis")):
                run,ms=measured(commands[name])
                status="ok"
                if name=="python":
                    assert run.returncode==0 and run.stdout.decode().strip()==expected
                elif run.returncode:
                    assert run.returncode==3 and b"E_RESOURCE" in run.stderr and not run.stdout
                    status="E_RESOURCE"
                else:
                    root=json.loads(run.stdout)["root"]["payload"]
                    if root["tag"]=="ok":
                        got=b"".join(int(x["value"]).to_bytes(4,"big") for x in root["payload"]["array"]).hex()
                        assert got==expected
                    else:
                        assert root["tag"]=="err" and root["payload"]["tag"]=="stopped"
                        status="stopped"
                measured_rows[name]={"state":status,"ms":round(ms,3)}
            samples.append(measured_rows)
        assert len({s["omnis"]["state"] for s in samples})==1
        result[target.name]={"bytes":target.stat().st_size,"expected":expected,"samples":samples,
                             "status":samples[0]["omnis"]["state"],
                             "medianMs":{k:median(s[k]["ms"] for s in samples) for k in ("omnis","python")}}
    assert result[program.name]["status"]=="ok"
    write(out/"costs.json",{"seed":sha256(seed.read_bytes()).hexdigest(),"checker":sha256(program.read_bytes()).hexdigest(),
                            "modelCalls":0,"files":result,"measure":"fresh process, file reading, hashing and result output"})
    print("PASS six raw-file hashes or explicit budget refusals, three process samples per tool and file")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=ROOT/"output/bootstrap-hash-0.23")
    main(p.parse_args().out)
