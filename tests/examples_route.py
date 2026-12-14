"""After scoring, use the actual public inputs for two failed edits. No model calls.

These deliberately hand-specified alternatives are development demonstrations only.
No private tests or grader solutions are read. No applying an edit to the project.
"""
import sys
from trial_route import OUT,EXE,BASE,LOG,read,lines,seal,digest
from native_echo import command
from alternatives_route import LIB,compare,proposal,ROOT

FILE=OUT/"reviewed-cases.json"

def study():
    assert read(OUT/"scores.json")["receipts"]==218
    runs=lines(LOG)
    proofs=[]
    for case in (2,3):
        p=BASE/str(case-1)/"app.ons"
        examples=p.with_name("public.examples")
        before=digest(p),digest(examples)
        r,=[r for r in runs if (r["project"]+1,r["seed"],r["arm"])==(case,17,"split")]
        step=next(h for h in r["history"] if h["action"].get("tool")=="edit")
        assert r["verdict"]["complete"] is False
        edits=step["action"]["changes"]
        menu=next(h["response"]["값목록"] for h in r["history"] if "값목록" in h.get("response",{}))
        if case==2:
            one,two=edits
            assert all(c["old"]=="0" and c["new"]=="6" for c in edits)
            variants=[edits,[one],[two]]
        else:
            wrong,=edits
            value=menu[wrong["site"]-1]["값"]
            assert step["response"]=={"error":"E_PATCH"} and (wrong["old"],wrong["new"],value)==('""','"우산 대여"','')
            variants=[[proposal(wrong["site"],value,word)] for word in (wrong["new"],"우산 대여")]
        report=compare(EXE,LIB,*command(p,examples),variants,temp=ROOT/"tmp")
        assert before==(digest(p),digest(examples))
        assert report["witnesses"]==[4]
        visible=report["rows"][3]["outputs"]
        if case==2:
            assert visible==["0","12","6","6"] and report["sameOnExamples"]==[[0],[1],[2,3]]
        else:
            import json
            assert list(map(json.loads,visible))==["",'"우산 대여"',"우산 대여"]
        assert all(row["outputs"]==visible if row["case"] in [4,6] else len(set(row["outputs"]))==1
                   for row in report["rows"])
        proofs.append(dict(case=case,original=edits,alternatives=variants,report=report))
    return dict(log=digest(LOG),postHoc=True,modelCalls=0,publicOnly=True,examples=proofs)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=study()
    if "--record" in sys.argv and not FILE.exists():seal(FILE,result)
    assert read(FILE)==result
    print("PASS",len(result["examples"]))
