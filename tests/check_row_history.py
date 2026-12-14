"""Compare new binaries to the last release. Verify old hashes against preserved originals."""
from test_row_stream import ROOT, STAGE, FILES, OUT, TOOL, save, digest, Path, tempfile, wire
import test_restore_query as prior
import test_argument_restore as older
import review_restore_query as model
from test_restore_trace import compare as compact
from concurrent.futures import ThreadPoolExecutor

def sources():
    manifest=older.read("verification")
    prev=OUT/"previous"
    release=prior.get("verification")
    assert digest(older.OUT/"verification.json")==release["priorReceipt"]
    changed=[]
    files=("src/seed/main.c","src/bootstrap/lower/expr_link.c","tests/file_probe.c")
    for p,h in manifest["files"].items():
        path=ROOT/p
        if p in files:
            assert digest(prev/"source"/path.name)==h
            assert digest(path)!=h
            changed.append(p)
        elif p in {"build/standalone/"+k for k in FILES}:assert digest(prev/"standalone"/path.name)==h
        else:assert digest(path)==h,p
    assert set(changed)==set(files)
    assert all(digest(older.OUT/p)==h for p,h in manifest["receipts"].items())
    assert all(digest(prev/"standalone"/p)==h for p,h in manifest["toolSha256"].items())
    for base,key in ((ROOT,"sha256"),(prior.OUT,"output")):
        for p,h in release[key].items():assert digest(base/p)==h,p
    return dict(prior=digest(prior.OUT/"verification.json"),priorOutputs=len(release["output"]),
                priorFiles=len(release["sha256"]),formerTool=manifest["toolSha256"],changed=changed,
                previousOutputs=len(manifest["receipts"]),previousFiles=len(manifest["files"]))

def main(w):
    rec=sources()
    binaries={p:digest(STAGE/p) for p in FILES}
    paths=[w/str(i) for i in range(3)]
    for p in paths:p.mkdir()
    with ThreadPoolExecutor(max_workers=3) as pool:
        a=pool.submit(older.collect,paths[0])
        b=pool.submit(prior.compare,paths[1])
        c=pool.submit(model.evaluate,paths[2])
        restore=a.result();control=b.result();replay=c.result()[0]
    # Compare all fields, including rejected requests, results, canonical bytes,
    # recorded replies and costs. Only the tool edition is supposed to change.
    assert restore["toolSha256"]==control["tools"]==replay["toolSha256"]==binaries
    assert restore==dict(older.read("restore"),toolSha256=binaries)
    assert control==dict(prior.get("checks"),tools=binaries)
    assert wire(replay)==wire(dict(prior.get("scores"),toolSha256=binaries))
    assert compact(replay)[0]==prior.get("projection")
    return dict(**rec,binaries=binaries,subsets=restore["subsets"],refusals=len(restore["guards"]["rejected"]),
                data=len(control["matrix"]),manual=len(control["direct"]),replayed=replay["modelCalls"])

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        verified=main(Path(d))
    save("history",verified)
    print("PASS",verified["subsets"],verified["data"],verified["replayed"])
