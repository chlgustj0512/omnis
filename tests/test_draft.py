"""Old projects only. Try accepting, overriding and corrupting a draft before grading."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sys
import trial_draft as t

def cases(home):
    projects=t.read(t.last.PROJECTS)["projects"]
    cases=t.read(t.last.SUITE)["cases"]
    tests=[]
    for label,i in [("accept",1),("baseline",1),("multiple",3),("conflict",17),("wrong-site",1),
                    ("wrong-old",1),("wrong-new",1),("invalid-image",1),("decline",1)]:
        base=t.last.BASE/str(i%16)
        p,c=projects[i%16],cases[i]
        path=home/label
        path.mkdir()
        image=path/"bad"
        image.write_bytes(b"invalid")
        arm="focus" if label=="baseline" else "split"
        expected=label not in ("multiple","conflict","baseline","invalid-image")
        def respond(messages,schema,j):
            op={"tool":"ask"}
            if j==0:
                assert len(messages)==2 and messages[1]["content"]==c["steps"][0]["request"]
                op={"tool":"list"}
            elif j==1:
                result=json.loads(messages[-1]["content"])
                draft=result.get("검토안")
                assert bool(draft)==expected,(label,result)
                first=result["편집후보"][0]["target"]
                action=dict(tool="edit",target=first,old=p["old"],new=c["new"],at=1)
                if draft:assert draft==action
                if label not in ("decline","multiple"):op=draft or action
                if label=="wrong-site":op["target"]=result["나머지표지"][0]
                if label=="wrong-old":op["old"]+=3
                if label=="wrong-new":op["new"]+=4
            return dict(answer=json.dumps(op),input=1,output=1)
        with patch.object(t.Candidate,"amount_image",image if label=="invalid-image" else t.IMAGE):
            x=t.execute(base,path,p,c,arm,respond)
        assert len(x["turns"])>=2
        saved=label in ("accept","baseline")
        assert x["verdict"]["saved"]==saved and x["commands"].count("save-literals")==int(saved)
        assert t.literal.files(base)==p["files"]
        if saved:assert x["verdict"]["complete"]
        if label in ("wrong-site","wrong-old"):assert x["turns"][1]["event"]=="편집거절"
        if label=="invalid-image":assert x["turns"][1]["result"]["error"]=="E_AMOUNT_CHECK"
        if label in ("wrong-new","conflict"):assert t.checked(x)[0]["code"]==(2 if label=="wrong-new" else 1)
        tests.append(dict(label=label,draft=expected,status=x["status"],saved=saved))
    return tests

def check():
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="제안 회귀 ") as d,t.on_host():
        items=cases(Path(d))
        assert t.count_retry.count(t.last)==t.read(t.last.OUT/"accounting.json")
        return dict(modelCalls=0,regression=128,developmentOnly=True,edits=items)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check()
    if "--record" in sys.argv:t.seal(t.OUT/"regression.json",data)
    print("PASS",data)
