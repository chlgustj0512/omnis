"""Exhaustively check every valid 1–3-row contract and a sample up to the limit."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/tools"))
from guard_review import CURRENT_GUARD_SHA, GUARD_SHA


def contracts():
    for n in range(1,4):
        for flags in product(range(3),repeat=n):
            for locks in product(range(2),repeat=n):
                yield flags,locks
    rng = Random(3149)
    for n in (4,8,32,64,127,128):
        for _ in range(4):
            flags = [rng.randrange(3) for _ in range(n)]
            yield flags,[rng.randrange(2) if x!=2 else 0 for x in flags]
            yield flags,[rng.randrange(2) for _ in range(n)]
    for flags,locks in [([],[]),([2,0],[0]),([2]*129,[0]*129),([2],[0,1]),
                        ([-1],[0]),([2],[2]),([10**100],[0]),([0],[-10**100])]:
        yield flags,locks


def oracle(flags,locks):
    size = len(flags)
    if not 0<size<=128 or len(locks)!=size:
        return '실패("E_KEEP_ROWS")'
    if not set(flags)<={0,1,2} or not set(locks)<={0,1}:
        return '실패("E_KEEP_CODE")'
    indices = set(range(1,size+1))
    writable = {i for i in indices if flags[i-1]==2}
    frozen = {i for i in indices if flags[i-1]==1 or locks[i-1]}
    if writable & frozen:
        return '실패("E_KEEP_CONFLICT")'
    if not writable:
        return '실패("E_KEEP_ONLY")'
    return f"성공({[sorted(writable),sorted(frozen)]})"


def check(exe):
    if not __debug__: raise ValueError("Assertions required")
    def run(*args):
        p = subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
        if p.returncode or p.stderr: raise RuntimeError(p.stderr.decode())
        return json.loads(p.stdout)
    calls = Counter()
    with TemporaryDirectory() as temp:
        image = Path(temp)/"유지계약.obc"
        run("build",ROOT/"src/stdlib/contracts/유지계약.omni",image)
        pinned = sha256(image.read_bytes()).hexdigest()
        assert pinned in (GUARD_SHA, CURRENT_GUARD_SHA)
        vectors = list(contracts())
        for start in range(0,len(vectors),8):
            args = []
            expected = []
            for flags,locks in vectors[start:start+8]:
                result = oracle(flags,locks)
                for method in ("유지계약::분리","유지계약::splitGoals"):
                    f,l = (json.dumps(x,separators=(",",":")) for x in (flags,locks))
                    args.extend(["--case",method,"--arg",f,"--arg",l])
                    expected.append((method,[f,l],result))
            info = run("run-many",image,*args)
            assert info["imageSha256"]==pinned and info["format"]=="omnis-batch/1"
            for i,(row,want) in enumerate(zip(info["results"],expected,strict=True)):
                assert row["type"]=="result<list<list<integer>>,text>"
                assert (row["entry"],row["args"],row["value"])==want
                if i%2: assert row["state"]==info["results"][i-1]["state"]
                calls["success" if want[-1].startswith("성공") else want[-1][4:-2]] += 1
    assert sum(calls.values())==628 and len(calls)==5
    return dict(cases=len(vectors),runs=sum(calls.values()),outcomes=dict(calls))


if __name__=="__main__":
    print(check(Path(sys.argv[1]).resolve(strict=True)))
