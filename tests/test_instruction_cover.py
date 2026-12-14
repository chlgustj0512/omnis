"""Reconstruct instruction boundaries and typed call operands from actual OBC bytes."""
from test_instruction import (ROOT,EXE,OUT,BEFORE,stats,get,save,checked,Path,tempfile,digest,json,sys)
from decode_instructions import decode,OPS
from collections import Counter

def run(w):
    cases=get("wire")["programs"]
    rows={};counts=Counter()
    for j,(name,record) in enumerate(cases.items()):
        p=ROOT/name;image=w/f"case{j}.obc"
        assert stats(EXE,p,image)==record
        assert digest(image)==get("corpus")["observations"]["byteIdentical"][name]["sha256"]
        report=decode(image.read_bytes())
        assert sum(report["counts"].values())==record["instructionRows"]
        assert len(report["links"])==record["callEdges"]
        assert report["instructionBytes"]==record["instructionBytes"]
        assert report["declarationBytes"]==record["declarationBytes"]
        counts.update(report["counts"])
        rows[name]=dict(sha256=digest(image),same=report["same"],counts=report["counts"])
    corpus=dict(counts)
    for name in ("generator","contracts"):
        image=EXE.parent/(name+".obc");report=decode(image.read_bytes())
        counts.update(report["counts"])
        rows[name]=dict(sha256=digest(image),same=report["same"],counts=report["counts"])
    return dict(binary=digest(EXE),programs=rows,corpus=corpus,total=dict(counts),missing=sorted(set(OPS)-counts.keys()))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=run(Path(d))
    print("PASS",sum(result["corpus"].values()),len(result["corpus"]),sum(result["total"].values()),result["missing"])
    if "--record"in sys.argv:save("coverage",result)
