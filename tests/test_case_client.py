"""Replay real answers through the host. Fixture UUIDs are supplied separately.
An answer can select an option but can never authorize a pending edit."""
import json
import tempfile
from pathlib import Path
from copy import deepcopy
from collections import Counter
from review_build_cases import (ROOT,OUT,STAGE,FILES,TOOL,QUERY,DEST,uid,ok,digest,revision,SIZES,Counts,
                                wire,fixture,review,pattern_menu,_rows,expected)
from trial_case_choices import MODELS

def rejects(fn,*a,**kw):
    try: fn(*a,**kw)
    except ValueError: return
    raise AssertionError("request accepted")

def local_patterns(p,plain,full):
    """Independent control for an editor already holding the same checked ONS.
    Only direct case children are in this benchmark. Read no output of the
    expanded query to determine the pattern."""
    package=json.loads(p.read_bytes())
    assert package["revision"]==plain["revision"]
    nodes={r["id"]:r for r in package["nodes"]}
    parents={v["id"]:n for n in nodes.values() for v in n["children"]}
    independent=deepcopy(plain)
    match=None
    for row in independent["matches"]:
        arm=parents[row["statement"]]
        assert arm["kind"]=="case"
        parent=parents[arm["id"]]
        assert parent["kind"]=="match" and parents[parent["id"]]["kind"]=="function"
        if match is None: match=parent
        assert match is parent
        row["trail"]=[{"control":0,"pattern":arm["attributes"]["pattern"]}]
    ref=match["attributes"]["value"]
    independent.update(controls=[{"kind":"match","expression":ref}],names={ref[1]:nodes[ref[1]]["attributes"]["name"]})
    options=_rows(plain,package["revision"],"간격")
    assert pattern_menu(independent,options)==pattern_menu(full,options)
    return independent

def audit():
    proof=json.loads((OUT/"cost.json").read_bytes())
    cost=Counts()
    counts=Counter()
    trials=[]
    for model in MODELS:
        d=OUT/"models"/model.replace(":","-")
        for k in ("trials","labels"):
            trials.extend(json.loads(x) for x in (d/(k+".jsonl")).read_bytes().splitlines())
    assert len(trials)==144
    offline=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        for n in SIZES:
            folder=Path(d)/str(n);folder.mkdir()
            src,tag,order,_=fixture(folder,n)
            rev=revision(src);case=proof["cases"][str(n)]
            assert digest(src)==case["sha256"] and order==case["order"]
            plain,full=[json.loads(case["1"][mode]["events"][0]["reply"]) for mode in ("writes","branches")]
            local_patterns(src,plain,full)
            for flag in ("writes","branches"):
                assert json.loads(ok(TOOL,"find-reads",src,rev,*QUERY,*DEST,"--"+flag))==(plain if flag=="writes" else full)
            def no_call(*args): raise AssertionError("no query before scope")
            for scope in ("iteration","one-time","unknown",None):
                assert review(None,None,None,*QUERY,into="간격",value=25,scope=scope,by_pattern=True,ask=no_call) is None
                counts["preQuery"]+=1
            rows=_rows(full,rev,"간격")
            for key in ("repeat","missing","computed","other-control","invalid","mixed","empty"):
                bad=deepcopy(full)
                t=bad["matches"][0]["trail"][0]
                if key=="repeat": t["pattern"]=bad["matches"][1]["trail"][0]["pattern"]
                if key=="missing": bad["matches"][0]["trail"]=[]
                if key=="computed": bad["controls"][0]["expression"]=["integer","0"]
                if key=="other-control": t["control"]=1
                if key=="invalid": t["pattern"]=["unknown"]
                if key=="mixed": bad["matches"][0]["inLoop"]=True
                if key=="empty": t["pattern"]=[]
                rejects(pattern_menu,bad,rows)
                counts["malformed"]+=1
            for answer in ('{"move":"성공"}','{"move":"미확인"}','{"move":"1"}','{"move":"실패","move":"실패"}',
                           '{"move":"실패","value":123}','{"move":"실패/기타"}'):
                rejects(review,TOOL,src,rev,*QUERY,into="간격",value=25,scope="statement",by_pattern=True,
                        ask=lambda *_:answer)
                counts["badReply"]+=1
            for j,row in enumerate(trials):
                size,index,style,seed=row["key"]
                if n!=size: continue
                mode="writes" if style=="writes" else "branches"
                def answer(items,schema):
                    assert schema==row["schema"]
                    assert items==json.loads(row["messages"][1]["content"])["후보"]
                    items.clear()
                    return row["answer"]
                choice=review(TOOL,src,rev,*QUERY,into="간격",value=25,scope="statement",
                              patterns=style=="branches",by_pattern=style=="labels",ask=answer)
                approved=uid(f"2-5-{order.index(index)+2}-1",tag) if index!=3 else None
                proceed=choice is not None and choice.selected.identity==approved
                assert proceed==row["verifiedEdit"]
                counts[style+"Trials"]+=1
                if choice is not None:
                    rejects(choice.confirmed,revision=rev,statement=choice.selected.identity,scope="iteration")
                    rejects(choice.confirmed,revision="0"*64,statement=choice.selected.identity,scope="statement")
                    if not proceed: rejects(choice.confirmed,revision=rev,statement=approved,scope="statement")
                if proceed:
                    events=case[str(index)][mode]["events"]
                    suffix=events[1:]
                    counts[style+"Edits"]+=1
                    w=folder/str(j);w.mkdir()
                    dest=w/"change.ons";img=w/"change.obc"
                    args=choice.confirmed(revision=rev,statement=approved,scope="statement").arguments(dest)
                    assert [v.name if isinstance(v,Path) else v for v in args]==events[2]["args"][2:]
                    for ev,cmd in zip(events[2:],[("edit-members",*args),("verify-members",*args),
                                ("build",dest,img),("check",img),("run",img)],strict=True):
                        assert ok(TOOL,*cmd).decode().strip()==ev["reply"]
                    assert [digest(dest),digest(img)]==case[str(index)][mode]["images"]
                    assert json.loads(events[-1]["reply"])==expected(index)
                else:
                    suffix=[{"status":"hold" if row["action"]=="hold" else "rejected"}]
                if style=="labels" and index!=3:
                    message={k:row[k] for k in ("messages","schema","answer")}
                    # Same model input and exact replay. Only the host side of
                    # the first query differs. No extra model invocation.
                    events=[case["1"]["writes"]["events"][0],message,*suffix]
                    offline.append({"tokens":cost(wire(events)),"correct":proceed})
            assert digest(src)==case["sha256"]
    good=sum(r["correct"] for r in offline)
    return {"toolSha256":proof["toolSha256"],"counts":dict(counts),"heldOrDenied":len(trials)-sum(r["verifiedEdit"] for r in trials),
            "knownDocument":{"tasks":len(offline),"success":good,"perCorrect":{
                k:round(sum(r["tokens"][k] for r in offline)/good,2) if good else None for k in offline[0]["tokens"]}}}

if __name__=="__main__":
    result=audit()
    (OUT/"case-client.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(result)
