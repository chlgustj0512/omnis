"""Replay the prefix up to the first mistaken edit. No synthetic success or further model turn."""
import tempfile
from pathlib import Path
from trial_approval import ROOT,LOG,PROJECTS,SUITE,BASE,read,lines,literal,on_host,f,prior

feedback=f.module("approval_feedback",ROOT/"src/tools/clauses/value_feedback.py")
class Assistant(feedback.ValueFeedback,prior.last.prior.before.Revised):
    pass

def exercise():
    projects=read(PROJECTS)["projects"]
    cases=read(SUITE)["cases"]
    checked=[]
    for row in lines(LOG):
        prefix=[]
        for turn in row["turns"]:
            op=turn["action"]
            if not op: continue
            if op["tool"]=="edit":
                if turn["event"]!="편집거절" or turn["result"].get("error")!="그 순번의 기존 정수를 확인해":
                    break
                i=row["project"]
                p=projects[i%len(projects)]
                path=BASE/str(i%len(projects))
                with on_host(),tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                    src,lock,*libs=literal.paths(path)
                    app=Assistant(src,lock,libs)
                    app.request_text=cases[i]["steps"][0]["request"]
                    app.w=Path(tmp)
                    app.p=path
                    app.expanded=False
                    for step in prefix:
                        assert step["tool"] in ("list","source")
                        app.accept(step,app.tools())
                    assert op["target"] in app.selected
                    assert app.offer_session==app.session and app.initial==app.hashes()
                    note=app.accept(op,app.tools())
                    assert note["error"]==turn["result"]["error"] and note["현재값"]==p["old"]
                    assert ("방향" in note["안내"])==(p["old"]==op["new"])
                    assert "new" not in note and "save-literals" not in [x["command"] for x in app.log]
                    assert not (app.w/"result").exists() and literal.files(path)==p["files"]
                    checked.append(dict(case=i+1,seed=row["seed"],arm=row["arm"],group=row["group"],note=note))
                break
            prefix.append(op)
    return checked
