"""Cross-check grouped comparison against original reports, state digests and independent partitions."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from random import Random
from itertools import product
import sys,subprocess,json
import trial_side as t
from trial_side import ROOT,OUT,read,digest,seal
import native_public as public
import test_scalar

EXE=OUT/"omnis.exe"
MODULE=OUT/"모으기.obc"
SOURCE=ROOT/"src/stdlib/groups/모으기.omni"
PREVIOUS=t.EXE
def cli(*args,exe=EXE):return test_scalar.cli(*args,exe=exe)
def partition(keys):
    by_key={}
    for n,k in enumerate(keys,1):by_key.setdefault(k,[]).append(n)
    return list(by_key.values())

def independent(result):
    rows=result["results"]
    expected=[]
    for positions in partition(r["id"] for r in rows):
        first=rows[positions[0]-1]
        edits=[n for n in positions if rows[n-1]["beforeState"]!=rows[n-1]["afterState"]]
        group=dict(id=first["id"],entry=first["entry"],cases=positions,changedCases=len(edits))
        if edits:group["firstChangedCase"]=edits[0]
        expected.append(group)
    assert len(expected)==result["entries"]
    assert sum(g["changedCases"] for g in expected)==result["changedCases"]
    assert sum("firstChangedCase" in g for g in expected)==result["changedEntries"]
    return expected

def equal_report(doc,grouped):
    assert set(grouped)==set(doc)|{"groups","groupingSha256"}
    assert grouped["groups"]==independent(doc)
    assert grouped["groupingSha256"]==digest(MODULE)
    assert all(grouped[k]==v for k,v in doc.items())

def native():
    checked=Counter()
    old_run=public.run
    def probe(*args,**kwargs):
        doc=old_run(*args,**kwargs)
        if args[0]=="compare-examples":
            grouped=old_run("group-examples",*args[1:],**kwargs)
            if doc is not None:
                equal_report(doc,grouped)
                checked["reports"]+=1
                checked["rows"]+=len(doc["results"])
                if kwargs.get("rc")==3:checked["mismatchedCounts"]+=1
            else:
                assert grouped is None
                checked["rejected"]+=1
        return doc
    with patch.multiple(public,EXE=EXE,OLD=PREVIOUS,run=probe,cli=cli):
        actual=public.check()
        assert public.compare_evidence(actual,read(public.OUT/"native.json"))
    assert checked["reports"]==12 and checked["mismatchedCounts"]==4
    return dict(originalRows=actual["checkedRows"],refusals=actual["errors"],comparison=dict(checked))

def groups():
    random=Random(144223)
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        target=Path(tmp)/MODULE.name
        assert SOURCE.read_bytes()==(OUT/SOURCE.name).read_bytes()
        cli("build",SOURCE,target)
        assert digest(target)==digest(MODULE)
        samples=[list(keys) for length in range(6) for keys in product("abc",repeat=length)]
        samples.extend([["한","한","한","","é","é",""],["🚲","자전거",'"이름"',"\\","\n","🚲","\\"]])
        for n in (1,2,3,4,8,16,32,64,127,128):
            samples.append([str(i) for i in range(n)])
            samples.append(["다시"]*n)
            samples.append([str(random.randrange(n)) for _ in range(128)])
        calls=[]
        def evaluate():
            doc=json.loads(cli("run-many",target,*[x for fn,a in calls for x in ["--case",fn,"--arg",a]]))
            assert digest(target)==doc["imageSha256"]
            for (name,raw),r in zip(calls,doc["results"],strict=True):
                assert r["entry"]==name and r["args"]==[raw]
                value=r["value"]
                assert value.startswith("성공(") and value.endswith(")")
                assert json.loads(value[3:-1])==partition(json.loads(raw))
        for i,keys in enumerate(samples):
            if calls and (len(calls)==48 or len(keys)>30):
                evaluate();calls.clear()
            calls.append(("모으기::"+("위치" if i%2==0 else "positionsByKey"),json.dumps(keys,ensure_ascii=False)))
        if calls:evaluate()
        assert cli("run",SOURCE,"모으기::위치","--arg",'["a","b","a"]')=="성공([[1, 3], [2]])"
    return dict(calls=len(samples),exhaustive=sum(3**i for i in range(6)),
                allSameAndUnique128=True,noNormalization=True,emptyKey=True)

def distinct():
    # 128 callable identities, same display value. Reverse lexical order and
    # numerical order differ from first occurrence order.
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        d=Path(tmp)
        src=d/"전부.omni";pack=d/"전부.ons"
        rows=list(range(1,129))
        src.write_bytes("\n\n".join(f"{k} 함수 시험{k}\n{k}-1 출력 정수\n{k}-2 반환 0" for k in rows).encode())
        cli("pack",pack,src)
        revision=read(pack)["revision"]
        f=d/"검사.examples"
        Random(813).shuffle(rows)
        cli("pin-examples",pack,revision,f,*[x for k in rows for x in ["--case",f"시험{k}"]])
        args=[pack,revision,pack,revision,f,digest(f),"--changed-entries","0"]
        result=json.loads(cli("group-examples",*args))
        equal_report(json.loads(cli("compare-examples",*args,exe=PREVIOUS)),result)
        assert len(result["groups"])==128
        assert [item["entry"] for item in result["groups"]]==[f"시험{k}" for k in rows]
        assert [item["cases"] for item in result["groups"]]==[[n] for n in range(1,129)]
        return len(rows)

def check():
    return dict(native=native(),library=groups(),distinct=distinct(),module=digest(MODULE),host=digest(EXE))
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check()
    if "--record" in sys.argv:seal(OUT/"native.json",data)
    assert data==read(OUT/"native.json")
    print(data)
