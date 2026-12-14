"""Run the inherited regression suites on the new native binary, including older model replays."""
import regress_actions as inherited
from item_actions import ROOT,EXE as KERNEL,Path,read,digest,patch,shutil,sys,checked,json
OUT=ROOT/"output/literals-0.23"
EXE=ROOT/"build/literals/omnis.exe"
PRIOR=ROOT/"output/clarify-0.23"
def copy_same(src,dst):
    if not dst.exists():
        dst.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(src,dst)
    assert digest(src)==digest(dst)
def prepare():
    assert digest(KERNEL)==digest(PRIOR/"omnis.exe")
    copy_same(EXE,OUT/EXE.name)
    copy_same(ROOT/"src/tools/Review-OmnisItems.ps1",OUT/"Review-OmnisItems.ps1")
    copy_same(KERNEL.parent/"stream.exe",EXE.parent/"stream.exe")
    for k in ("generator.obc","contracts.obc","profile.obc","contracts.omni","generator.omni"):
        # The embedded Omnis programs have not changed. Compare independent assemblies.
        assert digest(EXE.parent/k)==digest(KERNEL.parent/k)
        copy_same(KERNEL.parent/"fresh"/k,EXE.parent/"fresh"/k)
        assert digest(EXE.parent/k)==digest(EXE.parent/"fresh"/k)
def audit():
    with patch.multiple(inherited,EXE=EXE,OUT=OUT):
        return inherited.audit()
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
    with patch.multiple(inherited,EXE=EXE,OUT=OUT):
        for k in sys.argv[1:]or inherited.CHECKS:
            assert k in inherited.CHECKS
            inherited.run(k)
