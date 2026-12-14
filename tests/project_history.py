"""Reuse the previous release's evidence readers, preserving sealed inputs."""
from test_project_items import (EXE,BEFORE,OUT,ROOT,PRIOR,sys,Path,setup,json,patch,get,read,save,
                            checked,digest,shutil,tempfile)
from verify_layout import stable
import list_history as previous
import check_list_edit as single
import check_item_flows as flows
import review_list_edit as scoring
def run(w,k):
    with patch.multiple(previous,EXE=EXE,BEFORE=BEFORE,OUT=OUT,get=get,setup=setup):
        if k in previous.SUITE:return previous.run(w,k)
        if k=="proof":
            with patch.multiple(single,EXE=EXE,BEFORE=BEFORE):return single.test(w)
        if k=="flows":
            with patch.multiple(flows,EXE=EXE,BEFORE=BEFORE):return flows.run(w)
        if k=="comparison":
            with patch.multiple(scoring,EXE=EXE,BEFORE=BEFORE,get=get,OUT=OUT):return scoring.run(w)
    raise AssertionError(k)
def helpers():
    for path in (EXE,PRIOR/"tasks.json",PRIOR/"literal.obc",PRIOR/"Find-OmnisLiteral.ps1",PRIOR/"소량.ons"):
        dest=OUT/path.name
        if not dest.exists():shutil.copyfile(path,dest)
        assert digest(dest)==digest(path)
def compare(k,r):
    expected=dict(read(PRIOR/(k+".json")),binary=digest(EXE))
    if k=="queries":expected["basic"]["binary"]=digest(EXE)
    if k=="ai":expected["questions"]=digest(OUT/"questions.json")
    if k=="comparison":expected["answers"]=digest(OUT/"paired.json")
    if k not in ("functions","tables","timing"):
        assert stable(r)==stable(expected),[f for f in expected if stable(r[f])!=stable(expected[f])]
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    helpers()
    for k in sys.argv[1:]or [*previous.SUITE,"proof","flows","comparison"]:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d),k)
        compare(k,r)
        if not (OUT/(k+".json")).exists():save(k,r)
        if k!="timing":assert stable(get(k))==stable(r)
        print("PASS",k,r.get("summary","")if k in ("functions","tables")else "",flush=True)
