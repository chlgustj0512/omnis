"""Paired wall time for the optional extra checks. Not an AI task metric."""
from check_units import *
from time import perf_counter_ns
from statistics import median
def summary(rows):
    assert len(rows)==56
    assert {r["package"]for r in rows}=={f"{i}-{j}"for i in range(15)if i!=6 for j in (1,2)}
    assert all(sum(x["first"]==k for x in rows)==28 for k in ("check","build"))
    assert all(min(x["check"],x["build"])>0 for x in rows)
    return dict(medianMs={k:round(median(r[k]for r in rows)/10**6,3)for k in ("build","check")},
                byteIdentical=len(rows),sidecarBytes=sum(r["tableBytes"]for r in rows)//2)
def run(w):
    rows=[]
    for i,c in enumerate(json.loads((PREV/"trial/cases.json").read_bytes())["cases"]):
        if "sum"in c["kinds"]:continue
        for j in (1,2):
            pkg=PREV/"trial"/str(i)/f"unit{j}.ons"
            contract=w/f"{i}-{j}.units"
            contract.write_bytes(fill(template(pkg,contract),{" input ":"상자"," output":"원"}).encode())
            for rep in range(2):
                stem=f"{i}-{j}-{rep}"
                a=w/(stem+"a.obc");b=w/(stem+"b.obc")
                commands=[("build",("build",pkg,a)),("check",("units",pkg,"--check",contract,"--out",b))]
                if (rep+i+j)%2:commands.reverse()
                row=dict(package=f"{i}-{j}",first=commands[0][0],tableBytes=contract.stat().st_size)
                for label,args in commands:
                    start=perf_counter_ns()
                    call(*args)
                    row[label]=perf_counter_ns()-start
                assert a.read_bytes()==b.read_bytes()
                rows.append(row)
    return dict(binary=digest(EXE),unit="ns",summary=summary(rows),rows=rows)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        r=run(Path(d))
        if "--record"in __import__("sys").argv:save("timing",r)
        print("PASS",r["summary"])
