"""Check exact results, diagnostics, budget and paired native timing.

Prepare using tests/prepare_numbers.ps1. No third-party Python packages.
"""
import hashlib
import json
import random
import statistics
import subprocess
import tempfile
from fractions import Fraction as Q
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
build = ROOT / "build"
old = build / "baseline11/build"
probes = [build / f"num-{s}.exe" for s in ("base", "current", "debug")]
limit = 2**64-1
seed = 371219


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def generate():
    edges = [0, 1, -1, 9999, 10000, 2**32-1, 2**32, 2**63-1, -2**63,
             limit-1, limit, -limit, limit+1, -limit-1, 10**50,
             "1/2", "-2/3", f"{limit}/2", f"1/{limit}", f"1/{limit+1}",
             f"{limit+2}/3", "0.10", "1.2e-19", "1e32"]
    for a in edges:
        for b in edges:
            for op in "+-*/%?":
                yield a,op,b
        for b in (-7,-2,-1,0,1,2,3,8,"1/2",100001,limit+1):
            yield a,"^",b
    rng = random.Random(seed)
    def sample():
        n = rng.getrandbits(rng.choice([2,13,32,62,64,65,96,192]))
        d = rng.getrandbits(rng.choice([0,0,8,13,24,64,96]))+1
        return str(Q(n*rng.choice([1,-1]),d))
    for _ in range(3000):
        yield sample(),rng.choice("+-*/%?"),sample()


def oracle(a,op,b):
    x,y = Q(a),Q(b)
    if op == "+": return x+y
    if op == "-": return x-y
    if op == "*": return x*y
    if op == "/": return x/y if y else "E_ZERO_DIVIDE"
    if op == "?": return int(x>y)-int(x<y)
    if op == "%":
        if x.denominator!=1 or y.denominator!=1: return "E_TYPE"
        return x-int(x/y)*y if y else "E_ZERO_DIVIDE"
    if y.denominator!=1: return "E_TYPE"
    if abs(y)>100000: return "E_RESOURCE"
    if not x and not y: return "E_DOMAIN"
    return "E_ZERO_DIVIDE" if not x and y<0 else x**int(y)


def compare(trials):
    data = "".join(f"{a} {op} {b} {t}\n" for a,op,b,t in trials).encode()
    def run(binary):
        p = subprocess.run([binary],input=data,capture_output=True,check=True,timeout=120)
        rows = p.stdout.decode().splitlines()
        assert len(rows)==len(trials) and not p.stderr
        return rows
    base = run(probes[0])
    for binary in probes[1:]:
        for args,ref,row in zip(trials,base,run(binary),strict=True):
            assert row==ref,(binary,args,ref,row)
    return base,hashlib.sha256(data).hexdigest()


def verify():
    trials=[(*args,1000000) for args in generate()]
    rows,sha=compare(trials)
    budgets=[]
    for (a,op,b,_),row in zip(trials,rows,strict=True):
        result,ticks = row.split()
        assert result==str(oracle(a,op,b)),(a,op,b,result,oracle(a,op,b))
        if int(ticks):
            budgets.append((a,op,b,int(ticks)-1))
    limited,_=compare(budgets)
    assert all(row.startswith("E_RESOURCE ") for row in limited)
    return dict(cases=len(rows),cutoffs=len(limited),sha256=sha,seed=seed)


def bench(work):
    cases = [
        ("integer", "integer", 10000, "0", "x+7", 70000),
        ("fraction", "rational", 10000, "0", "x+(1/7)", Q(10000,7)),
        ("promote", "integer", 10000, str(limit), "(x+1)-1", limit),
        ("large", "integer", 10000, str(10**100), "x+7", 10**100+70000),
    ]
    result={}
    for name,ty,n,initial,expr,expected in cases:
        src=work/(name+".omni")
        source=(f"1 function main\n1-1 output {ty}\n1-2 var x type:{ty} value:{initial}\n"
                f"1-3 loop mode:times count:{n}\n1-3-1 set target:x value:({expr})\n1-4 return x\n")
        src.write_bytes(source.encode())
        image=work/(name+".obc")
        for i,folder in enumerate((old,build)):
            dest=image if not i else work/(name+"-new.obc")
            subprocess.run([folder/"omnis.exe","build",src,dest],check=True,capture_output=True)
            assert dest.read_bytes()==image.read_bytes()
        samples={"base":[],"current":[]}
        for r in range(15):
            order=list(samples)[::1 if r%2==0 else -1]
            for key in order:
                folder=old if key=="base" else build
                sample=json.loads(subprocess.check_output(
                    [folder/"omnis-bench-core.exe",image,"main","--obc"],timeout=20))
                assert sample["value"]==str(expected)
                samples[key].append(sample)
        result[name]=dict(source=source,source_bytes=src.stat().st_size,
                          image_bytes=image.stat().st_size,sha256=digest(image),samples=samples)
        for k,rows in samples.items():
            print(name,k,*(statistics.median(t[m] for t in rows)
                           for m in ("eval_ms","arena_eval","peak_working_set")))
    return result


if __name__=="__main__":
    manifest=json.loads((ROOT/"output/seed-0.11-2026-12-05/manifest.json").read_bytes())
    assert digest(old/"omnis.exe")==manifest["executable"]["sha256"]
    for fn in ("number.c","number.h","common.h"):
        assert digest(old.parent/"src/seed"/fn)==manifest["source_sha256"]["src/seed/"+fn]
    verified=verify()
    print(verified)
    with tempfile.TemporaryDirectory(dir=build) as tmp:
        measured=bench(Path(tmp))
    paths=probes+[folder/n for folder in (old,build) for n in ("omnis.exe","omnis-bench-core.exe")]
    paths+=[ROOT/"src/seed"/n for n in ("number.c","number.h","common.h")]
    paths+=[ROOT/"tests/number_probe.c", Path(__file__).resolve()]
    report=dict(verified=verified,paired=measured,
                sha256={p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    (build/"numbers.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
