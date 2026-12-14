"""Compatibility on the existing example corpus. Parsing only. Never execute the examples."""
import re,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from native_diagnostics import run,diag,OLD
from trial_diagnostics import OUT,ROOT,read,seal,digest

def check():
    rows={}
    examples=sorted((ROOT/"examples").rglob("*.omni"))
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        for i,src in enumerate(examples):
            src_hash=digest(src)
            out=Path(tmp)/f"{i}.ons"
            old=run("pack",out,src,exe=OLD)
            a=diag("diagnose",src,status=old.returncode)
            if old.returncode:
                assert not out.exists()
                assert a["code"]+": "+a["message"] in old.stderr.decode()
                assert f':{a["line"]} [{a["path"]}]' in old.stderr.decode()
                result=dict(code=a["code"],line=a["line"],path=a["path"])
            else:
                before=digest(out)
                doc=read(out)
                b=diag("diagnose",out,status=0)
                assert b["packageId"]==doc["packageId"] and b["revision"]==doc["revision"]
                assert a["input"]=="source" and b["input"]=="package" and a["statements"]==b["statements"]==len(doc["nodes"])
                assert digest(out)==before
                result=dict(code="OK",statements=b["statements"])
            assert digest(src)==src_hash
            rows[src.relative_to(ROOT).as_posix()]=dict(sha256=src_hash,**result)
    totals=Counter(x["code"] for x in rows.values())
    return dict(inputs=len(rows),results=dict(totals),files=rows,previous=digest(OLD))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report=check()
    f=OUT/"corpus.json"
    if "--record" in sys.argv and not f.exists():seal(f,report)
    assert report==read(f)
    print(report["inputs"],report["results"])
