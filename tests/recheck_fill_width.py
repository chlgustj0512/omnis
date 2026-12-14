"""Separate follow-up; never discard or replace the first four timings."""
import json
from pathlib import Path
from statistics import median
import tempfile
from test_build_fills import ROOT,STAGE,FILES,EXE,TOOL,OUT,PRIOR,previous,digest,ok
from review_build_members import wide
from review_build_types import sample

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:
        work=Path(td)
        bins={"previous":previous(work),"current":TOOL}
        src=wide(work,512)
        first=json.loads((OUT/"cost.json").read_bytes())
        assert first["toolSha256"]=={n:digest(STAGE/n) for n in FILES} and first["prior"]==digest(PRIOR)
        earlier=first["builds"][src.name];assert earlier["sourceSha256"]==digest(src)
        ref=work/"ref.obc";ok(EXE,"build",src,ref)
        assert digest(ref)==earlier["obcSha256"]
        rows=[]
        for i in range(12):
            pair={}
            for name in (list(bins) if i%2==0 else list(reversed(bins))):
                out=work/f"{i}-{name}.obc"
                rc,reply,err,s=sample([bins[name],"build",src,out])
                assert not rc and not err and digest(out)==digest(ref)
                pair[name]=s
            rows.append(pair)
        result={"toolSha256":first["toolSha256"],"prior":first["prior"],"source":digest(src),"image":digest(ref),
                "samples":rows,"ms":{k:median(x[k]["ms"] for x in rows) for k in bins}}
        (OUT/"width-recheck.json").write_text(json.dumps(result,indent=2),encoding="utf8")
        print("PASS 12 pairs",result["ms"])
if __name__=="__main__": main()
