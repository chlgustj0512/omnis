"""Run unchanged historic suites in a separate output tree, against the current tools."""
import test_build_routes as routes
from test_build_routes import ROOT, OUT as LAST, ZipFile, FILES, digest, json, Path, tempfile
OUT=ROOT/"output/build-isolation-0.23"
FRESH=ROOT/"build/omnis-isolation-seed.exe"
STRESS=ROOT/"build/omnis-isolation-stress.exe"
PRIOR=LAST/"OMNIS_반복작업과수량수정_Windows-x64.zip"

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
    OUT.mkdir(exist_ok=True,parents=True)
    routes.OUT=OUT;routes.FRESH=FRESH;routes.STRESS=STRESS
    routes.configure()

if __name__=="__main__":
    import sys
    setup()
    if sys.argv[1]=="routes":routes.main()
    elif sys.argv[1]=="launch":
        import test_launch_edit,test_task_pc_edit
        test_launch_edit.main()
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            routes.save("positions",test_task_pc_edit.positions(Path(folder)))
        assert routes.read('launch')['cases']==prior('launch')['cases']
    elif sys.argv[1]=="cost":
        import review_routes as r
        routes.save("edits",r.controls())
        r.baseline.previous=previous;r.baseline.PRIOR=PRIOR;r.baseline.save=routes.save
        r.baseline.main()
    else:raise ValueError(sys.argv[1])
