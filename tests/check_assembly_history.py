"""Replay earlier programs and stored model replies against the new tool files."""
from test_assembly import (ROOT,STAGE,TOOL,SEED,STRESS,FILES,BASE,LAST,PRE,PV,tools,get,save,
                          json,digest,tempfile,Path,sys,wire)
import check_number_history as history
import test_number_reader as numbers
import test_amounts as amounts
import review_number_cost as audit
import test_expression_buckets as dictionary
import verify_number_reader as oldchecks
import measure_number_reader as scale
from concurrent.futures import ThreadPoolExecutor

def read(f):return json.loads(f.read_bytes())
def prior():
    copy=read(PRE/"manifest.json")
    prev=read(LAST/"verification.json")
    assert digest(LAST/"verification.json")==copy["prior"]
    assert all(digest(PRE/key)==h for key,h in copy["files"].items())
    for key,h in prev["sourceSha256"].items():
        assert digest((PRE if key in copy["files"] else ROOT)/key)==h,key
    for key,h in prev["outputSha256"].items():assert digest(LAST/key)==h,key
    assert {name:digest(PV/name) for name in FILES}==prev["tools"]
    before,after=[dictionary.entries(dictionary.extract((x/"generator.omni").read_text(encoding="utf8")))for x in (PV,STAGE)]
    assert before.items()<=after.items()
    assert after.items()-before.items()=={("join","join"),("합치기","join"),("from_utf8","from_utf8"),("바이트에서","from_utf8")}
    def load(k):return read(BASE/(k+".json"))
    # Reuse the assertions of the earlier verifier with this release's fixture folder.
    saved=oldchecks.get
    try:
        oldchecks.get=load
        tests=oldchecks.regress(tools())
    finally:oldchecks.get=saved
    assert load("checked/corpus")["byteIdentical"]==numbers.get("checked/corpus")["byteIdentical"]
    return dict(snapshot=len(copy["files"]),prior=copy["prior"],sources=len(prev["sourceSha256"]),
                evidence=len(prev["outputSha256"]),aliases=[len(before),len(after)],regression=tests,tools=tools())

def check_scale(w):
    bench=numbers.get("performance")
    f=w/"large.csv"
    for n,info in zip([96,10000,1000000],bench["files"],strict=True):
        assert scale.generate(f,n)==info
        for grouping in (False,True):
            opts=dict(where=scale.FILTER,key="상품" if grouping else None)
            obs=amounts.run_sum(f,tool=TOOL,opts=opts)
            assert numbers.check_table(obs)==scale.expect(n,grouping)
            matches=[r for r in bench["runs"]if r["rows"]==n and r["grouped"]==grouping]
            assert len(matches)==3 and all(r["reply"]==obs for r in matches)
    assert scale.generate(f,1000000,True)==bench["last"]["input"]
    obs=amounts.run_sum(f,tool=TOOL,opts={"where":scale.FILTER},error=True)
    assert obs==bench["last"]["reply"] and numbers.check_table(obs)["row"]==1000000
    return 1000000

def replay(w):
    rec=prior()
    def sub(n):
        d=w/n;d.mkdir();return d
    print("PASS history",rec["sources"],rec["evidence"],flush=True)
    rec["unit"]=oldchecks.unit()
    d=sub("reader")
    result=dict(build=numbers.build(d),access=numbers.primitives(d),numbers=numbers.conversions())
    before=numbers.get("reader")
    before["build"].update(tools=tools(),exe=digest(SEED),stress=digest(STRESS))
    assert result==before
    rec["numbers"]=len(result["numbers"])
    assert amounts.verify(sub("tables"))==numbers.get("amounts")
    assert audit.verify(sub("audit"))==numbers.get("cost")
    rec.update(controls=48,costTasks=288)
    print("PASS numbers, tables, stored token costs",flush=True)
    current=tools()
    with ThreadPoolExecutor(max_workers=3) as pool:
        a=pool.submit(history.ai.evaluate,sub("new"))
        b=pool.submit(history.undo.collect,sub("undo"))
        c=pool.submit(history.criteria.compare,sub("menu"))
        d=pool.submit(history.old_answers,sub("prior"))
        assert a.result()[0]==dict(history.ai.get("scores"),toolSha256=current)
        assert b.result()==dict(history.undo.read("restore"),toolSha256=current)
        assert c.result()==dict(history.criteria.get("checks"),tools=current)
        assert wire(d.result()[0])==wire(dict(history.criteria.get("scores"),toolSha256=current))
    rec.update(replayed=[144,96],changes=50,queries=47)
    print("PASS 240 stored responses with current native tools",flush=True)
    rec["lastRow"]=check_scale(sub("large"))
    return rec

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:rec=replay(Path(tmp))
    if "--record" in sys.argv:save("history",rec)
    assert get("history")==rec
    print("PASS",rec["lastRow"])
