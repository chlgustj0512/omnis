"""Append-only correction to the grader. The editor and task hashes stay sealed.
A linked function's display path can differ from the authored source path."""
from trial_callflow import *
import trial_callflow as frozen
import callflow_fixture as scenario
from hashlib import sha256

def authored(c,x):
    side=c["names"].index(x["alias"])
    source=pin(layout(c,c["values"][side])[0],c["uid"]+"/"+str(side),1,True)
    ids={line.split()[0]:line.split('@id:"')[1].split('"')[0]for line in source.splitlines()if '@id:"'in line}
    path,=[k for k,v in ids.items()if v==x["statement"]["id"]]
    assert ids[path.split("-")[0]]==x["functionId"]
    assert source.splitlines()[0].split('"')[1]==x["packageId"]
    return path

def by_identity(actor,c,receipt,w,run):
    if receipt:
        x=receipt["change"]
        path=authored(c,x)
        receipt=dict(receipt,change=dict(x,statement=dict(x["statement"],path=path)))
    result=grade(actor,c,receipt,w,run)
    if receipt:result["authoredPath"]=path
    return result

def corrected_report(rows):
    # Keep the previous trial module's paths out of the current case loader.
    cfg,cases=inspect_suite()
    with patch.object(frozen,"inspect_suite",lambda:(cfg,cases)):
        return report(rows)
def correction():
    first=b"".join(LOG.read_bytes().splitlines(keepends=True)[:2])
    assert sha256(first).hexdigest()=="aa26e98c114977bace83c54e741a954659eb5218608b63252223ec55c00ddeb4"
    assert digest(SUITE)=="03f63692683b4abe5e6ae3b6ea63b28f9886a107609e7b7d5b14504b62f77fbb"
    return dict(suite=digest(SUITE),protocol=digest(LOCK),runner=digest(Path(__file__)),
                prefix=sha256(first).hexdigest(),completedBeforeFix=2,abortedAt=3,
                issue="display path 3-3 vs authored 2-3; join statement and owner by ID",
                modelCallsInAbortedAttempt=0,abortedWallTimeMs=None)
def replay(live=False):
    assert read(BASE/"grader.json")==correction()
    with patch.object(scenario,"grade",by_identity),patch.object(frozen,"report",corrected_report):
        return play(live)
if __name__=="__main__":
    assert __debug__
    if "--seal"in sys.argv:
        assert len(LOG.read_bytes().splitlines())==2
        sealed(BASE/"grader.json",correction())
    else:
        result=replay("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",result)
        assert result==get("trial")
        print("PASS",result["episodes"],result["calls"],result["pairedCounts"])
