"""Regression entry point for the linked item transaction."""
import test_requirements as old
from test_requirements import (ROOT,SOURCE,PRIOR as OLDER,
    CHECKS,EXTRAS,base,stats,links,perf,measure,driver,read,checked,digest,patch,shutil,sys,
    json,Path,tempfile,ExitStack,contextmanager,OUTPUTS)
import test_body_evidence as body
import test_body_facts as facts
import measure_body_profile as commands

from test_list_edit import EXE as OLD_BUILD,OUT as PRIOR
EXE=ROOT/"build/project-items/omnis.exe"
OUT=ROOT/"output/project-items-0.23"
BEFORE=PRIOR/"omnis.exe"
def get(k):return read(OUT/(k+".json"))
def save(k,data):
    with patch.object(driver,"OUT",OUT):driver.save(k,data)

previous_inspect=old.inspect
def inspect(r):
    result=previous_inspect(r)
    assert r["typeReader"]=="omnis" and 0<r["typeChunks"]<=r["typeWords"]<=r["typeBytes"]
    assert r["functionReader"]=="omnis" and 0<r["functionChunks"]<=r["functionWords"]<=r["functionBytes"]
    return result

@contextmanager
def setup():
    with ExitStack()as stack:
        stack.enter_context(patch.multiple(old,OUT=OUT,PRIOR=PRIOR,BEFORE=BEFORE,EXE=EXE,OLD_BUILD=OLD_BUILD,inspect=inspect))
        for m in (body,facts,commands):
            stack.enter_context(patch.multiple(m,EXE=EXE,BEFORE=BEFORE))
        stack.enter_context(patch.object(commands,"get_old",lambda:digest(OLD_BUILD.parent/"profile.obc")))
        yield

def run(w,k):
    with setup():
        if k=="facts":return facts.run()
        if k=="evidence":return body.run(w)
        if k=="commands":return commands.run(w)
        return old.run(w,k)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for k in sys.argv[1:] or (*CHECKS,*tuple(EXTRAS)[:-1],"operand-view","codec","controls","rows","rules","evidence","facts"):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=run(Path(d),k)
        assert data["binary"]==digest(EXE)
        if k in ("performance","linked-times","controls","operand-view","commands") and (OUT/(k+".json")).exists() and get(k)["binary"]==digest(EXE):
            print("New samples (archive unchanged)",data.get("summary",data.get("results")))
        else:save(k,data)
        print("PASS",k,flush=True)
