"""Re-check the historical flow inputs using this release's tools and retain the exact evidence set."""
import rem_release
rem_release.setup()
import verify_build_demand as legacy
from test_build_routes import ROOT,OUT,tools,digest,read,save,Path,tempfile
from test_build_demand import FRESH,STRESS

NAMES=("shifts","logic","reread","demand","contract","shift-flow","vectors","board","cards",
       "suggestions","board-replay","clarify","clarify-replay","locations","focus","positions","launch")

def evidence():
    files=[OUT/(name+".json") for name in NAMES]
    for n in ("captures","launches","siblings"):files.extend(sorted((OUT/n).glob("*")))
    return dict(toolSha256=tools(),fresh=digest(FRESH),stress=digest(STRESS),
                files={f.relative_to(OUT).as_posix():digest(f) for f in files})

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        legacy.replay_checks(Path(folder))
    save("history",evidence())
    print("PASS historical replay",flush=True)
