"""Reuse the earlier Python AST and Omnis structural checks on today's host."""
import operand_controls as controls
import operand_delta as delta
from test_wire_profile import EXE,BEFORE,ROOT,PRIOR,patch,Path,sys,tempfile,read,digest,save
from verify_layout import stable
def run(w):
    ref=read(PRIOR/"controls.json");old=read(PRIOR/"delta.json")
    with patch.multiple(controls,EXE=EXE,BEFORE=BEFORE):current=controls.compare(w)
    assert stable(current)==stable(dict(ref,binary=digest(EXE)))
    with patch.multiple(delta,EXE=EXE,BEFORE=BEFORE,get=lambda k:current if k=="controls" else None):
        changes=delta.run(w)
    assert changes==dict(old,binary=digest(EXE))
    return dict(binary=digest(EXE),controls=current,changes=changes)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("controls",r)
    print("PASS Python AST and three deltas")
