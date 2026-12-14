"""Run unchanged predecessor suites against the current executable.
Keep the original reference build (list-edit) for its historical differential checks."""
from item_actions import *
from verify_layout import stable
from contextlib import ExitStack
import test_project_items as suite
import project_market as market
import check_project_items as transactions
import check_item_policy as policy
import check_project_scope as scope
import review_project_items as selection
import trial_unseen as replays
import unseen_edit as sandbox
import check_list_edit as one
import check_item_flows as flows
from hashlib import sha256

CHECKS=[*suite.CHECKS,*(k for k in suite.EXTRAS if k!="linked-times"),
        "codec","operand-view","rules","rows","controls","evidence","facts",
        "transactions","policy","scope","selection","unseen","proof","flows"]
def baseline(k):
    expected=read(PRIOR/(k+".json"))
    assert expected["binary"]==digest(BEFORE),k
    expected["binary"]=digest(EXE)
    if k=="controls":
        for name in ("controls","changes"):
            assert expected[name]["binary"]==digest(BEFORE)
            expected[name]["binary"]=digest(EXE)
    if k=="rows":expected["stream"]=digest(EXE.parent/"stream.exe")
    return expected

def execute(w,k):
    with ExitStack()as stack:
        for m in (suite,transactions,policy,market,scope,selection,sandbox,one,flows):
            stack.enter_context(patch.object(m,"EXE",EXE))
        stack.enter_context(patch.object(scope,"OUT",OUT))
        if k=="transactions":return transactions.tests(w)
        if k=="policy":return policy.run(w)
        if k=="scope":return scope.run(w)
        if k=="selection":return selection.review()
        if k=="proof":return one.test(w)
        if k=="flows":return flows.run(w)
        if k=="unseen":
            r=replays.play()
            assert r==read(PRIOR/"unseen.json")
            return dict(r,binary=digest(EXE))
        return suite.run(w,k)

def signature(v):
    return sha256(json.dumps(stable(v),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def run(k):
    expected=baseline(k)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        v=execute(Path(d),k)
    assert stable(v)==stable(expected),(k,[f for f in v if stable(v[f])!=stable(expected.get(f))])
    result=dict(binary=digest(EXE),name=k,reference=digest(PRIOR/(k+".json")),checked=signature(v))
    path=OUT/"regression"/(k+".json");path.parent.mkdir(exist_ok=True)
    if not path.exists():path.write_bytes(wire(result).encode())
    assert read(path)==result
    print("PASS",k,flush=True)
def audit():
    for k in CHECKS:
        assert read(OUT/"regression"/(k+".json"))==dict(binary=digest(EXE),name=k,reference=digest(PRIOR/(k+".json")),checked=signature(baseline(k)))
    return len(CHECKS)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    copy()
    for k in sys.argv[1:] or CHECKS:
        assert k in CHECKS
        run(k)
