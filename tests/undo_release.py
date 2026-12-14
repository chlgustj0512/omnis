"""Run unchanged historic suites in a separate output tree, against the current tools."""
import test_build_routes as routes
from test_build_routes import ROOT, ZipFile, FILES, digest, json, Path, tempfile
LAST=ROOT/"output/build-args-0.23"
OUT=ROOT/"output/build-undo-0.23"
FRESH=ROOT/"build/omnis-opt-seed.exe"
STRESS=ROOT/"build/omnis-opt-stress.exe"
PRIOR=LAST/"OMNIS_두주문_Windows-x64.zip"

def prior(name):
    return json.loads((LAST/(name+".json")).read_bytes())

def previous(w):
    stage=w/"frozen";stage.mkdir()
    assert digest(PRIOR)==prior("verification")["zipSha256"]
    with ZipFile(PRIOR) as z:
        for f in FILES:(stage/f).write_bytes(z.read(f))
    assert {f:digest(stage/f) for f in FILES}==prior("verification")["toolSha256"]
    return stage/FILES[0]

def setup():
    import args_release as old
    old.OUT=OUT;old.FRESH=FRESH;old.STRESS=STRESS
    old.setup()
    assert routes.OUT==OUT

if __name__=="__main__":
    import sys
    setup()
    if sys.argv[1]=="launch":
        import test_launch_edit,test_task_pc_edit
        test_launch_edit.main()
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            routes.save("positions",test_task_pc_edit.positions(Path(folder)))
        assert routes.read('launch')['cases']==prior('launch')['cases']
    elif sys.argv[1]=="locations":
        import test_launch_location as tests
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            result=tests.evaluate(Path(folder))
            routes.save("locations",result)
            assert result["perSuccess"]==prior("locations")["perSuccess"]
    elif sys.argv[1]=="cost":
        import review_routes as r
        routes.save("edits",r.controls())
        r.baseline.previous=previous;r.baseline.PRIOR=PRIOR;r.baseline.save=routes.save
        r.baseline.main()
    elif sys.argv[1] in ("test_build_rem","test_launch_slot","review_launch_slot","replay_rem_history","test_build_demand","test_truth_demand","test_launch_focus","test_build_shifts","test_shift_flow","test_shift_contract","test_launch_board","review_board_replay","test_build_logic","test_launch_clarify","review_clarify"):
        # Retain the earlier comparisons against their original controls.
        import runpy
        sys.argv=sys.argv[1:]
        runpy.run_module(sys.argv[0],run_name="__main__")
    else:raise ValueError(sys.argv[1])
