"""Measure preserving all reads when only the first displayed score changes."""
import json
from pathlib import Path
import sys
import tempfile

from benchmark import Counts, measure
from compare import wire
from file_effect_trials import EXE, OUT, PY_READ, ROOT, common_ops, python_run, python_version
from file_effects import first_change, located
from review_member_edit import file_hash, overview, review, run

sys.path.insert(0,str(ROOT/"tests"))
from test_file_sites import forms
from test_files import fn, OPEN, SOURCE, entry


def read_sources(n):
    typ="array<integer,2>"
    score=fn(1,"score",[],"integer",["const base value:5","return base"])
    adapter=fn(2,"apply",[("v","integer")],"integer",["return v+4"])
    body=fn(3,"body",[("inputFile",SOURCE)],f"result<{typ},file.error>",[
        OPEN,"var pos type:integer value:0","var step type:integer value:1",
        f"if value:score()=9\n@-1 then\n@-1-1 set target:pos value:{n-1}\n@-1-2 set target:step value:-1"
        "\n@-2 else\n@-2-1 set target:pos value:0",
        f"loop mode:times count:{n}\n@-1 const item value:propagate(file.byte_at(r,pos))\n@-2 set target:pos value:pos+step",
        f"return ok({typ}.of(score(),8))"])
    py=PY_READ.replace("((0, 1) if score() == 5 else (1, 0))",f"(range({n}) if score() == 5 else reversed(range({n})))")
    return score+adapter+body+entry(typ),py


def main():
    counts=Counts()
    sizes={}
    for n in (3,17,97):
        source,py=read_sources(n)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            work=Path(tmp)
            _,pkg,_=forms(EXE,work,f"reads-{n}",source)
            file=work/"data.bin"
            file.write_bytes(b"A"*n)
            args=["--read-file",file]
            cap=work/"return.jsonl"
            cap.write_bytes(run(EXE,"trace-operands",pkg,"--members","--call-sites",*args))
            def check(**opts):
                return review(cap,pkg,["0"],9,arguments=[("file",file)],call_adapter="apply",**opts)
            samples=[]
            for i in range(3):
                old,old_cost=measure(lambda:check(file_effects="returns-only"))
                guarded,strict_cost=measure(check)
                assert all(c["available"] for c in old["choices"].values())
                assert guarded["choices"]["single"]["available"] and not guarded["choices"]["shared"]["available"]
                good=work/f"safe-{i}.ons"
                _,save_cost=measure(lambda:check(publish="single",ticket=guarded["review"],out=good))
                def control():
                    return [python_run(python_version("read",scope,py),"read",file) for scope in (None,"single","shared")]
                controls,py_cost=measure(control)
                samples.append({"returnOnlyReview":old_cost,"fileReview":strict_cost,"recheckAndSave":save_cost,
                                "pythonThreeAstBuildsAndRuns":py_cost})
            wrong=work/"returns-only.ons"
            check(file_effects="returns-only",publish="shared",ticket=old["review"],out=wrong)
            logs=[]
            for k,path in enumerate((pkg,good,wrong)):
                trace=run(EXE,"trace-files",path,"--effects",*args).splitlines()
                rows=list(located(trace))
                ops=common_ops([r["operation"] for r in rows])
                assert ops==controls[k][1] and controls[k][0]==[5 if k==0 else 9,8]
                root=json.loads(trace[-1])["root"]["payload"]["payload"]["array"]
                assert [int(v["value"]) for v in root]==controls[k][0]
                assert len(rows)==n+2
                logs.append(rows)
            witness=guarded["choices"]["shared"]["fileEffects"]
            assert witness["firstDifference"]["index"]==2
            assert [witness["firstDifference"][k]["operation"]["offset"] for k in ("before","after")]==[0,n-1]
            envelope={"task":"Change the displayed score to 9 only if every file operation is preserved.",
                      "proposed":"shared","review":guarded["review"],"before":[5,8],"after":[9,8]}
            action={"decision":"hold","event":"read","index":2}
            def exchange(view):
                return counts(wire([envelope,view,action,{"published":False,"verified":True}]))
            sizes[str(n)]={"samples":samples,"nativeCompactSourceTokens":counts(run(EXE,"show",pkg,"--lang","en","--compact").decode()),
                           "typedPythonSourceTokens":counts(py),"eventsPerRun":n+2,"firstDifference":witness["firstDifference"],
                           "exchangeTokens":{"full":exchange({"beforeEvents":logs[0],"afterEvents":logs[2]}),
                                             "witness":exchange({k:v for k,v in witness.items() if not k.endswith("Sha256")}),
                                             "action":exchange(first_change(witness))},
                           "oldEligible":[s for s,v in old["choices"].items() if v["available"]],
                           "newEligible":[s for s,v in guarded["choices"].items() if v["available"]],
                           "overviewTokens":counts(wire(overview(guarded)))}
    (OUT/"costs.json").write_text(json.dumps({"runtime":file_hash(EXE),"modelCalls":0,"sizes":sizes},
                                         ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS 3/17/97 ordered reads, 9 guarded saves and Python read-order controls")


if __name__=="__main__":
    main()
