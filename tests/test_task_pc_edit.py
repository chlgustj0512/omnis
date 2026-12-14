"""Two launches in a single statement. The same integer occurs in all four argument positions."""
from test_build_routes import (ROOT,OUT,TOOL,EXE,FRESH,STRESS,tools,ok,execute,packed,Path,read,save,digest,json,tempfile)
from review_task_audit import uid
def two_calls(x=3,y=3):
    return f"""1 function wrap
1-1 input a type:integer
1-2 input b type:integer
1-3 output result<integer,text>
1-4 return ok(a+b)

2 function main
2-1 output result<list<task<integer,text>>,task.start_error>
2-2 return ok([propagate(task.start(wrap(b:3,a:{x}))),propagate(task.start(wrap(a:{y},b:3)))])
"""

def positions(w):
    tag="double"
    p=packed(w,tag,two_calls());stamp=digest(p);rev=json.loads(p.read_bytes())["revision"]
    f=json.loads(ok(TOOL,"build",p,w/"double.obc","--review-tasks"))["taskFlow"]
    a,b=f["sites"]
    assert a["start"]["id"]==b["start"]["id"] and a["start"]["pc"]!=b["start"]["pc"]
    out=[]
    for j,row in enumerate((a,b)):
        s=row["start"];args=[s["id"],str(s["pc"]),row["target"]["id"],uid("1-1",tag),"3","7"]
        sub=w/str(j);sub.mkdir()
        expected=digest(packed(sub,tag,two_calls(y=7) if j else two_calls(x=7)))
        for t,tool in enumerate((TOOL,FRESH,STRESS)):
            dest=sub/f"result{t}.ons"
            ok(tool,"replace-task-int",p,rev,dest,*args)
            assert digest(dest)==expected and digest(p)==stamp
        out.append(dict(position=s["pc"],sha256=expected))
    assert out[0]["sha256"]!=out[1]["sha256"]
    # Selecting only part of an expression must not change the candidate.
    other=w/"nested";other.mkdir()
    source=two_calls("3+0",3)
    q=packed(other,tag,source);rev2=json.loads(q.read_bytes())["revision"]
    f2=json.loads(ok(TOOL,"build",q,other/"nested.obc","--review-tasks"))["taskFlow"]
    node=f2["sites"][0]["start"];dest=w/"not-created.ons"
    bad=execute(TOOL,"replace-task-int",q,rev2,dest,node["id"],str(node["pc"]),*args[2:])
    assert bad.returncode and not dest.exists() and b"E_PATCH" in bad.stderr
    return dict(toolSha256=tools(),package=stamp,statement=a["start"]["id"],cases=out,expressionRejected=True)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data=positions(Path(folder))
        save("positions",data)
        print("PASS",data["cases"])
