"""Replay stored responses. Canonicalize only the pairs encoded as JSON arrays."""
from unittest.mock import patch
import sys
import trial_aim as t

def replay():
    execute=t.judge.execute
    count=0
    def event(*args,**kwargs):
        nonlocal count
        row=execute(*args,**kwargs)
        for item in row["audits"]:
            pairs=item["expected"]
            assert all(type(p) is tuple and len(p)==2 and type(p[0]) is int and type(p[1]) is str for p in pairs)
            assert dict(pairs)=={i:g["value"] for g in item["goals"] for i in g["cases"]}
            item["expected"]=[list(p) for p in pairs]
            count+=1
        return row
    with patch.object(t.judge,"execute",event):t.play(False)
    return dict(log=t.digest(t.LOG),responses=t.digest(t.RESPONSES),sessions=len(t.lines(t.LOG)),
        modelCalls=0,originalTime=True,host=t.digest(t.EXE),suite=t.digest(t.SUITE),goalLists=count)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=replay()
    file=t.OUT/"replay.json"
    if "--record" in sys.argv:t.seal(file,result)
    assert t.read(file)==result
    print("PASS",result)
