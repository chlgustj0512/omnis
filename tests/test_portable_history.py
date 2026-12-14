"""Re-evaluate frozen replies, building the same canonical candidates on the single-file tool."""
from test_portable import (ROOT,OUT,EXE,Path,tempfile,ThreadPoolExecutor,copy_exe,save,read,digest,
                           json,sys,checked,PRIOR)
from unittest.mock import patch
from contextlib import ExitStack
from collections import Counter
import review_restore_columns as columns
import review_restore_query as query
import test_argument_restore as restore
import test_build_impact as impact
import test_build_stages as stages
from test_restore_query import get as previous
from test_assembly import LAST
from test_number_reader import check_table
from test_amounts import run_sum
from measure_number_reader import generate,FILTER,expect

def replay(w):
    exe=copy_exe(w)
    binary={exe.name:digest(exe)}
    with ExitStack() as changes:
        for module in (columns,query,restore,impact):
            changes.enter_context(patch.object(module,"TOOL",exe))
        changes.enter_context(patch.object(stages,"STAGE",exe.parent))
        changes.enter_context(patch.object(stages,"FILES",(exe.name,)))
        old=w/"prior";new=w/"now";old.mkdir();new.mkdir()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(query.evaluate,old)
            b=pool.submit(columns.evaluate,new)
            first=a.result()[0];second=b.result()[0]
        assert first==dict(previous("scores"),toolSha256=binary)
        assert second==dict(columns.get("scores"),toolSha256=binary)
    rows=first["trials"]+second["trials"]
    assert len(rows)==240
    report=dict(binary=digest(exe),replayed=[len(first["trials"]),len(second["trials"])],
                outcomes=dict(Counter(x["outcome"]for x in rows)),commands=dict(Counter(
                    c["command"][0]for x in rows for c in x["commands"])),newModelCalls=0)
    print("PASS frozen replies",report,flush=True)
    p=read(LAST/"performance.json")
    data=w/"금액.csv"
    assert generate(data,1000000)==p["files"][-1]
    image=w/"새계산.obc"
    checked(exe,"build",LAST/"합산.ons",image)
    assert digest(image)==digest(LAST/"합산.obc")
    opts={"where":FILTER,"key":"상품"}
    table=run_sum(data,tool=exe,image=image,opts=opts)
    assert check_table(table)==expect(1000000,True)
    assert [r["reply"]for r in p["runs"]if r["grouped"] and r["rows"]==1000000]==[table]*3
    assert generate(data,1000000,True)==p["last"]["input"]
    err=run_sum(data,tool=exe,image=image,opts={"where":FILTER},error=True)
    assert err==p["last"]["reply"] and check_table(err)["row"]==1000000
    assert list(exe.parent.iterdir())==[exe]
    return dict(**report,orders=check_table(table),error=check_table(err))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:r=replay(Path(folder))
    save("history",r)
    print("PASS",r["orders"],r["error"])
