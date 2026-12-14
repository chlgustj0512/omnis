"""Reconcile the one post-trial file rename with the unchanged, sealed trial."""
from pathlib import Path
from hashlib import sha256
import json

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"output/reach-0.23"
OLD=OUT/"as-tested"

def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()

def check(frozen,current):
    # The older trial 115 scans omnis_*.py. Verify both complete inventories,
    # with the three protocol inputs compared in full before and after the move.
    proof=OUT/"trial-proof.json"
    assert fingerprint(proof)=="3c4dfca0a229a78f68173ff19148b304ae8fa1dfd10b01476de768d84b689141"
    for k,h in json.loads(proof.read_text("utf8"))["files"].items():
        archived=OLD/k
        assert fingerprint(archived if archived.exists() else ROOT/k)==h,k
    assert {**frozen,"files":{}}=={**current,"files":{}}
    before,after=frozen["files"],current["files"]
    a,b="src/tools/omnis_reach.py","src/tools/reach_view.py"
    assert before.keys()-after.keys()=={a} and after.keys()-before.keys()=={b}
    assert before[a]==after[b]==fingerprint(ROOT/b)
    driver,fixture="tests/trial_reach.py","tests/reach_fixture.py"
    assert {k for k in before.keys()&after.keys() if before[k]!=after[k]}=={driver,fixture}
    for file,previous,replacement in [
        (driver,b"    assert cfg==protocol()",b"    from path_reach import check\n    check(cfg,protocol())"),
        (fixture,a.encode(),b.encode())]:
        raw=(OLD/file).read_bytes()
        assert raw.count(previous)==1
        assert raw.replace(previous,replacement)==(ROOT/file).read_bytes()
    for k,h in after.items():
        assert fingerprint(ROOT/k)==h,k
