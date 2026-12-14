"""Alternate fresh native processes. Never treat an aborted run as a timing."""
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import subprocess

root=Path(__file__).resolve().parents[1]
old=root/"output/seed-0.14-2026-12-06"
build=root/"build"
manifest=json.loads((old/"manifest.json").read_bytes())
pressure=json.loads((old/"pressure14.json").read_bytes())
def digest(file):
    return sha256(file.read_bytes()).hexdigest()
for case in pressure["cases"]:
    assert digest(old/case["name"])==case["sha256"]
assert pressure["release_sha256"]==manifest["executable"]["sha256"]

def run(exe,*args,failure=False):
    p=subprocess.run([exe,*args],capture_output=True,timeout=30,env=dict(os.environ,PATH=""))
    if failure:
        assert p.returncode==3 and not p.stdout and b"E_RESOURCE" in p.stderr and b"[1-5-1]" in p.stderr,p
        return "E_RESOURCE"
    assert p.returncode==0 and not p.stderr,p
    return p.stdout.decode().strip()

source=(old/"pressure14.omni").read_text(encoding="utf8")
lookup="""1 function 주함수
1-1 output option<integer>
1-2 const xs value:[1,2,3]
1-3 var picked type:option<integer> value:some(0)
1-4 loop mode:times count:60000
1-4-1 set target:picked value:xs[2]
1-5 return picked
"""
counter="""1 function 주함수
1-1 output integer
1-2 var n type:integer value:0
1-3 loop mode:times count:60000
1-3-1 set target:n value:n+1
1-4 return n
"""
out={"previous_manifest":digest(old/"manifest.json"),"repeats":9,"cases":{},"sha256":{}}
with TemporaryDirectory(dir=build) as tmp, ZipFile(old/"baseline.zip") as archive:
    tmp=Path(tmp)
    for name,want in (("omnis.exe",manifest["executable"]["sha256"]),
                      ("omnis-bench-core.exe",manifest["measurement"]["bench_sha256"])):
        raw=archive.read("build/"+name)
        assert sha256(raw).hexdigest()==want
        (tmp/name).write_bytes(raw)
        out["sha256"][name]={"old":want,"new":digest(build/name)}
    for label,program,expected in [("copies-2000",source,"1"),("copies-256",source.replace("2000","256"),"1"),
                                   ("lookup",lookup,"있음(2)"),("counter",counter,"60000")]:
        large=label=="copies-2000"
        src=old/"pressure14.omni" if large else tmp/(label+".omni")
        if not large: src.write_bytes(program.encode())
        image=tmp/(label+".obc")
        base=old/"pressure14.obc" if large else tmp/("base-"+label+".obc")
        run(build/"omnis.exe","build",src,image)
        if not large: run(tmp/"omnis.exe","build",src,base)
        assert image.read_bytes()==base.read_bytes()
        row=out["cases"][label]={"source":digest(src),"image":digest(image),"image_bytes":image.stat().st_size,"modes":{}}
        for mode,path,cmd,flags in (("tree",src,"run",[]),("core",src,"run-ir",["--ir"]),("saved",base,"run",["--obc"])):
            data=row["modes"][mode]={}
            builds=[("old",tmp),("new",build)]
            for name,folder in builds:
                failed=name=="old" and large
                result=run(folder/"omnis.exe",cmd,path,failure=failed)
                assert result==("E_RESOURCE" if failed else expected)
                data[name]={"result":result,"samples":[]}
            for i in range(out["repeats"]):
                for name,folder in builds[::1 if i%2==0 else -1]:
                    if large and name=="old": continue
                    sample=json.loads(run(folder/"omnis-bench-core.exe",path,"주함수",*flags))
                    assert sample["value"]==expected
                    if name=="new" and label.startswith("copies"):
                        assert sample["gc_cycles"]>0 and sample["gc_eval_peak"]>=sample["arena_eval"]
                    data[name]["samples"].append(sample)
            for name,result in data.items():
                samples=result["samples"]
                if not samples: continue
                stats=result["median"]={k:median(x[k] for x in samples) for k in samples[0] if k!="value"}
                print(label,mode,name,round(stats["eval_ms"],2),
                      round(stats.get("gc_eval_peak",stats["arena_eval"])/2**20,3),
                      round(stats["peak_working_set"]/2**20,3),stats.get("gc_cycles",0))
(build/"memory.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
