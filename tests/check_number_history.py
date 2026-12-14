"""Compare to two preserved releases without re-signing any old executable or evidence."""
import json,tempfile
from pathlib import Path
import test_row_stream as rows
from test_row_stream import ROOT,STAGE,FILES,TOOL,SEED,PROBE,STRESS,digest,wire,run
import review_restore_columns as ai
import test_restore_columns as logs
import test_argument_restore as undo
import test_restore_query as criteria
from review_restore_query import evaluate as old_answers
from concurrent.futures import ThreadPoolExecutor

OUT=ROOT/"output/number-reader-0.23"
PRE=OUT/"previous"
def get(k):return json.loads((OUT/(k+".json")).read_bytes())
def save(k,data):
    f=OUT/(k+".json")
    if f.exists():assert data==get(k),k
    else:
        f.parent.mkdir(exist_ok=True,parents=True)
        f.write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())
def tools():return {p:digest(STAGE/p) for p in FILES}
def prior():
    copies=get("previous/manifest")
    def old(key):
        return PRE/key.removeprefix("build/") if key in copies else ROOT/key
    for name,h in copies.items():assert digest(old(name))==h,name
    receipt=ai.get("verification"); last=rows.get("verification")
    assert receipt["prior"]==digest(rows.OUT/"verification.json")
    assert last["priorReceipt"]==digest(criteria.OUT/"verification.json")
    assert receipt["tools"]==last["tools"]=={k:digest(PRE/"standalone"/k)for k in FILES}
    for inputs,folder,output in [(receipt["sha256"],ai.OUT,receipt["output"]),
                                  (last["sourceSha256"],rows.OUT,last["outputSha256"])]:
        for name,h in inputs.items():assert digest(old(name))==h,name
        for name,h in output.items():assert digest(folder/name)==h,name
    assert all(digest(criteria.OUT/k)==v for k,v in criteria.get("verification")["output"].items())
    return dict(snapshot=len(copies),prior=digest(ai.OUT/"verification.json"),rows=receipt["prior"],
                standaloneBefore=receipt["tools"],current=tools())
def replay(w):
    old=prior();current=old["current"]
    spaces=[w/str(i) for i in range(5)]
    for f in spaces:f.mkdir()
    # The CSV test includes one real Windows grant lock and injected short reads.
    actual=rows.check(spaces[0])
    assert actual==dict(rows.get("rows"),tools=current)
    with ThreadPoolExecutor(max_workers=3) as pool:
        a=pool.submit(ai.evaluate,spaces[1])
        b=pool.submit(undo.collect,spaces[2])
        c=pool.submit(criteria.compare,spaces[3])
        d=pool.submit(old_answers,spaces[4])
        assert a.result()[0]==dict(ai.get("scores"),toolSha256=current)
        assert b.result()==dict(undo.read("restore"),toolSha256=current)
        assert c.result()==dict(criteria.get("checks"),tools=current)
        assert wire(d.result()[0])==wire(dict(criteria.get("scores"),toolSha256=current))
    assert logs.compare()==ai.get("projection")
    return dict(**old,restored=50,queries=47,oldModelReplies=144,newerModelReplies=96,
                priorRows=len(actual["compare_random"]),publicPrograms=len(actual["programs"]))
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:result=replay(Path(temp))
    save("history",result)
    print("PASS",result["newerModelReplies"],result["oldModelReplies"],result["restored"])
