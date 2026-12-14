"""Measure reviewed, deterministic edits with increasing numbers of real entry inputs."""
from collections import Counter
import json
from pathlib import Path
import random
import sys
import tempfile
from unittest.mock import patch

from omnis_view import EXE, ROOT
sys.path.insert(0,str(ROOT/"tests"))
from benchmark import Counts, measure
from compare import wire
from test_file_sites import call, forms, sha
from test_files import fn
import review_member_edit as editor


def root(round_no,score):
    return {"type":"array<integer,3>","array":[{"type":"integer","value":str(x)} for x in
            (score,score if round_no>0 else 0,round_no)]}


def main():
    base = ROOT/"output/entry-cases-0.23"
    base.mkdir(exist_ok=True,parents=True)
    code = fn(1,"point",[],"integer",["const calibration value:5","return calibration"])+fn(
        2,"main",[("roundNumber","integer")],"array<integer,3>",["var other type:integer value:0",
        "if value:roundNumber>0\n@-1 then\n@-1-1 set target:other value:point()\n@-2 else\n@-2-1 set target:other value:0",
        "return array<integer,3>.of(point(),other,roundNumber)"])
    count = Counts()
    evidence = {"executable":sha(EXE.read_bytes()),"source":code,"modelCalls":0,"sizes":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work = Path(temp)
        _,pkg,_ = forms(EXE,work,"rounds",code)
        cap = work/"baseline.jsonl"
        cap.write_bytes(call(EXE,"trace-operands",pkg,"--members","--arg","0"))
        def step(n, trial):
            inputs = [*range(1-n,0),1] if n else []
            config = {"format":"omnis-review-cases/1","cases":[{"name":f"경기 {v}","args":[{"value":str(v)}],
                      "expect":{"single":"selected","shared":{"result":root(v,9)}}} for v in inputs]}
            casefile = work/f"cases-{n}.json"
            casefile.write_text(json.dumps(config,ensure_ascii=False),encoding="utf8")
            def review(**kw):
                return editor.review(cap,pkg,["0"],9,arguments=[("value","0")],cases=casefile if n else None,**kw)
            calls = Counter()
            original = editor.run
            def tracked(exe, command, *args):
                calls[command] += 1
                return original(exe,command,*args)
            with patch.object(editor,"run",tracked):
                report, preview_cost = measure(review)
                preview_calls = dict(calls)
                dest = work/f"candidate-{n}-{trial}.ons"
                saved, save_cost = measure(lambda:review(publish="shared",ticket=report["review"],out=dest))
            assert preview_calls["patch"]==preview_calls["replace-read-int"]==1
            assert preview_calls["result-tree"]==3*(n+1)
            assert bool(report["choices"]["single"]["available"])==(n==0) and report["choices"]["shared"]["available"]
            for v in [0,*inputs]:
                actual = json.loads(call(EXE,"result-tree",dest,"--arg",str(v)))["root"]
                assert actual == root(v,9)
            short = editor.overview(report)
            receipt = editor.overview(saved)
            action = {"scope":"shared","review":report["review"]}
            # The case configuration is charged in full for a cold exchange.
            # A previously selected configuration can instead be referenced by digest.
            cold = {"tool":"review","packageRevision":report["base"],"captureSha256":report["captureSha256"],
                    "member":["0"],"new":9,"args":[{"value":"0"}],"cases":config if n else None}
            bound = {**cold,"cases":editor.seal(config) if n else None}
            token_rows = {}
            for name, view in (("overview",short),("details",report)):
                token_rows[name] = {"view":count(wire(view)),"cold":count(wire([cold,view,action,receipt])),
                                    "bound":count(wire([bound,view,action,receipt]))}
            if n:
                assert short["choices"]["single"]["cases"]["failedCount"]==1
                witness = short["choices"]["single"]["cases"]["firstFailure"]["witness"]
                assert witness["path"]==["1"] and witness["after"]["value"]=="9"
                token_rows["counterexampleView"] = count(wire(editor.case_view(report,"경기 1")))
            record = evidence["sizes"].setdefault(str(n),{"tokens":token_rows,"review":report["review"],
                "previewCalls":preview_calls,"candidateRevision":receipt["revision"],"measurements":[]})
            assert record["review"]==report["review"] and record["tokens"]==token_rows
            record["measurements"].append({"preview":preview_cost,"recheckAndSave":save_cost})
        jobs = [(n,k) for n in (0,1,8,32) for k in range(3)]
        random.Random(540).shuffle(jobs)
        for n,k in jobs: step(n,k)
    assert len({s["candidateRevision"] for s in evidence["sizes"].values()})==1
    (base/"costs.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print("12 verified publications, 0/1/8/32 additional inputs, 3 tokenizer counts")


if __name__=="__main__": main()
