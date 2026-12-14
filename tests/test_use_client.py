"""Run only independently verified and approved requests through the real tools."""
from collections import Counter
import json
from pathlib import Path
import tempfile
from review_build_collections import (ROOT,OUT,FILES,STAGE,TOOL,fixture,previous,uid,revision,
                                      digest,QUERY,LABELS,SIZES,result,MODES)
from test_write_uses import find,ok,review_use,refuse
from trial_use_choices import MODELS,trial
from write_selection import review

def audit():
    models=trial(True)
    tasks=json.loads((OUT/"cost.json").read_bytes())
    totals=Counter()
    responses=[]
    for model in MODELS:
        path=OUT/"models"/model.replace(":","-")/"trials.jsonl"
        rows=list(map(json.loads,path.read_bytes().splitlines()))
        assert len(rows)==len({tuple(r["key"]) for r in rows})==48
        responses.extend(rows)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        for n in SIZES:
            case=tasks["cases"][str(n)]
            pkg,text,tag,order=fixture(w,n)
            assert digest(pkg)==case["sha256"]
            rev=revision(pkg)
            for mode,tool,flags in (("uses",TOOL,("--uses",)),("function",old,("--writes",))):
                expected=json.loads(case["1"][mode]["events"][0]["reply"])
                assert find(pkg,flags,tool)==expected
            for j,row in enumerate(responses):
                size,index,mode,seed=row["key"]
                if size!=n: continue
                # Only the trusted task fixture can specify the approval.
                approved=uid(f"1-{4+order.index(index)*2}",tag) if index<3 else None
                args=dict(into="분",scope="statement",value=25)
                exe=old if mode=="function" else TOOL
                if mode=="function":
                    def replay(items,schema):
                        assert items==json.loads(row["messages"][1]["content"])["후보"] and schema==row["schema"]
                        return row["answer"]
                    draft=review(exe,pkg,rev,*QUERY,**args,ask=replay)
                else:
                    label=LABELS[int(row["action"])] if row["action"] in ("0","1","2") else None
                    draft=review_use(exe,pkg,rev,*QUERY,**args,destination=label)
                proceed=draft is not None and draft.selected.identity==approved
                assert proceed==row["verifiedEdit"]
                if not proceed:
                    if draft is not None: refuse(draft.confirmed,revision=rev,statement=approved,scope="statement")
                    totals[mode+"Blocked"]+=1
                    continue
                item=case[str(index)][mode]
                events=item["events"][item["queries"]:]
                folder=w/str(j);folder.mkdir()
                dest=folder/"change.ons";image=folder/"change.obc"
                fields=draft.confirmed(revision=rev,statement=approved,scope="statement").arguments(dest)
                assert [v.name if isinstance(v,Path) else v for v in fields]==events[1]["args"][2:]
                for actual,cmd in zip(events[1:],[("edit-members",*fields),("verify-members",*fields),
                                      ("build",dest,image),("check",image),("run",image)],strict=True):
                    assert ok(exe,*cmd).decode().strip()==actual["reply"]
                assert item["images"]==[digest(dest),digest(image)] and json.loads(events[-1]["reply"])==result(index)
                totals[mode+"Edits"]+=1
            assert digest(pkg)==case["sha256"]
    for key in ("function","uses"):
        assert totals[key+"Edits"]==models["combined"][key]["edit"]["correct"]
        assert totals[key+"Blocked"]+totals[key+"Edits"]==48
    return {"toolSha256":{k:digest(STAGE/k) for k in FILES},"counts":dict(totals)}

if __name__=="__main__":
    report=audit()
    (OUT/"replay.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS replay",report["counts"])
