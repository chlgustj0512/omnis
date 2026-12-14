"""Replay real replies against newly queried menus. Only independent fixture
commands are executed. A model reply never chooses a path or authorizes a write."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from test_build_fills import ROOT, OUT, TOOL, QTY, FILES, STAGE, digest, revision, rejected
from trial_fill_choices import checked_cases, TASKS, MODELS, wire
from review_build_types import Counts

sys.path.insert(0, str(ROOT/"experiments/ai_view"))
from member_selection import propose, _select


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid proposal succeeded")


def guard_tests(view, work):
    report=json.loads(view["initial"][0]["reply"])
    rev=report["revision"]
    errors=['{}', '[]', 'null', '{"move":true}', '{"move":"01"}', '{"move":"사본"}',
            '{"move":"1","move":"0"}','{"move":"1","argv":[]}', '{"move":1}',
            '{"move":"3"}', '{"move":"--and"}', '{"move":["1"]}', '{"move":"1"} []']
    for raw in errors:
        reject(_select,report,rev,"number",lambda *_:raw)
    def forbidden(*_):
        raise AssertionError("invalid menu offered")
    reject(_select,report,"0"*64,"number",forbidden)
    for mutation in ({"choice":0},{"into":"원본"},{"into":"보류"},{"from":None},{"into":None}):
        bad=deepcopy(report)
        bad["matches"][1].update(mutation)
        reject(_select,bad,rev,"number",forbidden)
    partial=deepcopy(report)
    partial["matches"].pop()
    reject(_select,partial,rev,"number",forbidden)
    repeated=json.loads((OUT/"fills.json").read_bytes())["destinations"]["a"]
    reject(_select,repeated,repeated["revision"],"number",forbidden)
    def tamper(menu,schema):
        menu[1]["이름"]="일반"
        schema["properties"]["move"]["enum"][1]="0"
        return '{"move":"1"}'
    # Change the working copy between the read and the approved command.
    snapshot=work/"current.ons"
    snapshot.write_bytes((work/"3/orders3.ons").read_bytes())
    plan=propose(TOOL,snapshot,rev,*QTY,value=6,style="number",ask=tamper)
    assert plan.into=="사본" and plan.previous=="추가수량"
    reject(plan.arguments,snapshot)
    other=(work/"24/orders24.ons").read_bytes()
    snapshot.write_bytes(other)
    dest=work/"stale.ons"
    rejected("E_REVISION",TOOL,"edit-members",*plan.arguments(dest))
    assert not dest.exists() and snapshot.read_bytes()==other
    return {"invalidAnswers":len(errors),"invalidMenus":8,"samePath":True,"editedMenuIsolated":True,
            "changedRevisionRejected":True}


def audit():
    models=json.loads((OUT/"models.json").read_bytes())
    routes=json.loads((OUT/"routes.json").read_bytes())
    tools={name:digest(STAGE/name) for name in FILES}
    assert models["toolSha256"]==routes["toolSha256"]==tools
    counts=Counts()
    with TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        views={n:checked_cases(work,n,counts) for n in TASKS}
        assert {str(n):case for n,case in views.items()}==models["cases"]
        guards=guard_tests(views[3],work)
        replay=[]
        for model in MODELS:
            log=OUT/"models"/model.replace(":","-")/"trials.jsonl"
            rows=[json.loads(line) for line in log.read_bytes().splitlines()]
            assert len(rows)==36
            for row in rows:
                n,t,style,seed=row["key"]
                path=work/str(n)/f"orders{n}.ons"
                case=views[n]
                def respond(menu,schema):
                    assert schema==row["schema"]
                    assert wire({"요청":TASKS[n][t],"후보":menu})==row["messages"][-1]["content"]
                    return row["answer"]
                choice=propose(TOOL,path,revision(path),*QTY,value=6,style=style,ask=respond)
                action="hold" if choice is None else choice.into
                assert action==row["action"]
                steps=case["outcomes"][action]["label"]["events"]
                if choice is not None:
                    args=choice.arguments(work/"edit.ons")
                    assert args[0]==path and args[1]==revision(path) and args[2]==work/"edit.ons"
                    for event,op in zip(steps[:2],("edit-members","verify-members"),strict=True):
                        assert event["args"]==[TOOL.name,op,*[v.name if isinstance(v,Path) else v for v in args]]
                else:
                    assert not steps
                envelope={k:row[k] for k in ("messages","schema","answer")}
                tokens=counts(wire([*case["initial"],envelope,*steps]))
                replay.append(dict(model=model,key=row["key"],answer=action,correct=row["correct"],
                                   expected=row["expected"],before=row["transcript"],after=tokens,
                                   modelTokens=row["modelTokens"]))
                assert digest(path)==case["package"] and not (work/"edit.ons").exists()
        summary={}
        for style in ("number","label"):
            group=[r for r in replay if r["key"][2]==style]
            active=[r for r in group if r["expected"]!="hold"]
            successful=sum(r["correct"] for r in active)
            stats=routes["summary"][style]
            assert len(group)==36 and len(active)==24 and successful==stats["correctEdits"]
            for phase,route in (("before",style),("after","label")):
                for encoder,total in stats[route]["total"].items():
                    assert sum(r[phase][encoder] for r in group)==total
                    edit_tokens=sum(r[phase][encoder] for r in active)
                    assert round(edit_tokens/successful,2)==stats[route]["perCorrectEdit"][encoder]
            summary[style]={"requests":len(active),"correctEdits":successful,
                            "modelTokensPerCorrectEdit":round(sum(x["modelTokens"] for x in active)/successful,2),
                            "before":stats[style]["perCorrectEdit"],"after":stats["label"]["perCorrectEdit"]}
        return {"toolSha256":tools,"guards":guards,"sameDecision":len(replay),"newModelCalls":0,
                "plans":sum(r["answer"]!="hold" for r in replay),"summary":summary,"replay":replay}


if __name__=="__main__":
    data=audit()
    (OUT/"selection.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",data["guards"],data["plans"],data["summary"])
