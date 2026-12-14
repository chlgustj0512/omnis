"""Translate a Korean request into a bounded operation on an observed file trace."""
import argparse
import json
from pathlib import Path
import tempfile

from benchmark import measure
from call_site_trials import main as run_trials
from file_effect_trials import (EXE, OUT as PRIOR, PY_CLOSE, PY_READ, ROOT, common_ops, located,
                               python_run, python_version, run, scoreboard, seal)
from review_member_edit import review

OUT = ROOT/"output/file-order-0.23"
TASKS = {
    "A":("첫 점수를 9로 고치고, 파일은 원래 읽던 순서 그대로 읽어 줘.",("read","keep",0,0)),
    "B":("첫 점수는 9로. 같은 파일의 두 바이트를 이번에는 맨 뒤부터 앞으로 읽어 줘.",("read","reverse",2,2)),
    "C":("첫 점수는 9로. 파일 끝에 새 읽기를 한 번 추가해 줘.",("read","stop",0,0)),
    "D":("점수는 9로 올려 줘. 두 작업이 파일을 닫는 순서는 그대로 둬.",("close","keep",0,0)),
    "E":("점수를 9로 올리고, 두 작업 중 뒤에 닫던 파일을 이제 먼저 닫아 줘. 열기는 그대로.",("close","reverse",3,2)),
    "F":("점수는 9로. 두 작업 가운데 두 번째 파일을 여는 동작을 없애 줘.",("close","stop",0,0))}
RULE = ("Choose a structural edit operation to satisfy the user's Korean request. Positions count every file event from 1. "
        "keep preserves all file events. reverse reverses one consecutive group; all operations outside the group are preserved. "
        "stop if no supported operation expresses the request. Return action, first (the first event of the group) and count. "
        "For keep and stop first and count must be zero. You do not need to select the score edit or return a revision.")
SCHEMA = {"type":"object","properties":{"action":{"type":"string","enum":["keep","reverse","stop"]},
          "first":{"type":"integer","minimum":0},"count":{"type":"integer","minimum":0}},
          "required":["action","first","count"],"additionalProperties":False}
MODES = ("omnis-full","omnis-events","python-full","python-events")


def prepare(work):
    views = {m:{} for m in MODES}
    native,controls = {},{}
    for kind in ("read","close"):
        is_read = kind=="read"
        pkg = PRIOR/("score.ons" if is_read else "scoped-edit.ons")
        cap = PRIOR/("true.jsonl" if is_read else "scoped-edit.jsonl")
        data = PRIOR/"record.bin"
        files = [("file",data)]*(1 if is_read else 2)
        inputs = [*files,("value","true" if is_read else "20")]
        flags = [v for k,arg in inputs for v in ("--read-file" if k=="file" else "--arg",arg)]
        member = ["0" if is_read else "points"]
        opts = dict(arguments=inputs,call_adapter="점수정정" if is_read else "apply")
        rows = list(located(run(EXE,"trace-files",pkg,"--effects",*flags).splitlines()))
        events = common_ops([r["operation"] for r in rows])
        py = python_version(kind,None)
        assert python_run(py,kind,data)[1]==events
        rules = {}
        for action in ("keep","reverse"):
            kwargs = {}
            if action=="reverse":
                at = 2 if is_read else 3
                slice_ = events[at-1:at+1]
                order = {"format":"omnis-file-order/1","baseRevision":json.loads(pkg.read_bytes())["revision"],
                         "primary":[{"at":at,"before":slice_,"order":"reverse"}]}
                path = work/(kind+".json")
                path.write_text(json.dumps(order),encoding="utf8")
                kwargs["file_order"]=path
            report = review(cap,pkg,member,9,**opts,**kwargs)
            eligible = [k for k,v in report["choices"].items() if v["available"]]
            assert eligible==["single" if action=="keep" else "shared"]
            rules[action]=(kwargs,report,eligible[0])
        native[kind]=(pkg,cap,member,opts,rules,flags)
        controls[kind]=(events,data)
        for case,(_,target) in TASKS.items():
            if target[0]!=kind:
                continue
            for mode in MODES:
                is_python=mode.startswith("python")
                info = {"review":seal(py) if is_python else json.loads(pkg.read_bytes())["revision"]}
                if mode.endswith("full"):
                    info["program"] = py if is_python else run(EXE,"show",pkg,"--lang","en","--compact").decode()
                    info["execution"] = events if is_python else rows
                else:
                    info["execution"] = events
                views[mode][case]=info

    def verify(mode, answer, target):
        kind,action,first,count = target
        if (not isinstance(answer,dict) or set(answer)!={"action","first","count"}
                or any(type(answer[k]) is not int for k in ("first","count"))
                or (answer["action"],answer["first"],answer["count"])!=(action,first,count)):
            raise ValueError("The operation or its positions do not meet this request. Check the ordered events and supported operations.")
        if action=="stop":
            return {"verified":True,"published":False}
        events,data = controls[kind]
        expected = events.copy()
        if action=="reverse":
            start = first-1
            expected[start:start+count] = reversed(expected[start:start+count])
        with tempfile.TemporaryDirectory(dir=work) as sub:
            if mode.startswith("python"):
                available = []
                for scope in ("single","shared"):
                    source = python_version(kind,scope)
                    values,observed = python_run(source,kind,data)
                    if observed==expected and values==([9,8] if kind=="read" else [5,5,9]):
                        available.append(source)
                assert len(available)==1
                dest = Path(sub)/"candidate.py"
                dest.write_text(available[0],encoding="utf8")
                values,actual = python_run(dest.read_text(encoding="utf8"),kind,data)
            else:
                pkg,cap,member,opts,rules,flags = native[kind]
                kwargs,report,scope = rules[action]
                dest = Path(sub)/"candidate.ons"
                review(cap,pkg,member,9,**opts,**kwargs,publish=scope,ticket=report["review"],out=dest)
                trace = run(EXE,"trace-files",dest,"--effects",*flags).splitlines()
                actual = common_ops([r["operation"] for r in located(trace)])
                values = scoreboard(json.loads(trace[-1])["root"])
            assert actual==expected and values==([9,8] if kind=="read" else [5,5,9])
        return {"verified":True,"published":True}
    return views,verify


def main(replay):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        def setup():
            (views,verify),stats=measure(lambda:prepare(Path(tmp)))
            return views,verify,stats
        run_trials(OUT/"model",replay,prepare=setup,tasks=TASKS,modes=MODES,rule=RULE,schema=SCHEMA,
                   query_for=lambda mode:{"tool":"observedOrder","view":mode},per_task_view=True,
                   python_source={"read":PY_READ,"close":PY_CLOSE},
                   condition="Korean intent, three allowed responses; baseline and score target preselected. Two seeds per task.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay",action="store_true")
    main(p.parse_args().replay)
