"""Exercise edits by actual launch position, preserving the pinned identities."""
from test_build_routes import (ROOT,OUT,TOOL,FRESH,STRESS,EXE,tools,demo,ok,parsed,packed,execute,Path,sha,
                               save,read,digest,json,wire,tempfile,SIZES)
from test_write_history import refuse
from launch_edit import review
from source_fixture import pin
from review_task_audit import uid

VARIANTS={
    3:((1,0,2),("거짓,거짓","참,거짓","참,참")),
    24:((2,1,0),("거짓,거짓,거짓","거짓,참,참","참,참,참")),
    97:((0,2,1),("거짓,거짓,거짓,거짓","참,거짓,참,거짓","참,참,참,참")),
}
NAMES=("없음","일부","전부")

def open_case(w,tag,src):
    w.mkdir();p=packed(w,tag,src);b=w/"before.obc"
    flow=json.loads(ok(TOOL,"build",p,b,"--review-tasks"))["taskFlow"]
    raw=ok(TOOL,"audit-tasks",b,"--events","--responsibility")
    doc=json.loads(p.read_bytes());log=parsed(raw,b)
    params=dict(revision=doc["revision"],stamp=sha(raw),image=digest(b),target="포장",formal="수량",old=3)
    return p,flow,raw,log,params

def generate(w,n,*,verify=False):
    order,patterns=VARIANTS[n]
    tag=f"send{n}";src=demo(n,order,templates=patterns)
    p,flow,raw,log,params=open_case(w,tag,src)
    place=OUT/"launches";place.mkdir(exist_ok=True)
    for name,data in [(p.name,p.read_bytes()),(tag+".jsonl",raw),(tag+".obc",(w/"before.obc").read_bytes())]:
        if verify:assert (place/name).read_bytes()==data
        else:(place/name).write_bytes(data)
    view=review(TOOL,p,raw,**params)
    before=sum(pattern.count("참") for pattern in patterns)*3
    assert log.end["value"]==f"성공({before})"
    table=view.menu()
    assert [row.label for row in view.rows]==[NAMES[j] for j in order]
    assert [row["status"] for row in flow["sites"]]==[("drop","mixed","wait")[j] for j in order]
    edits={}
    for i,k in enumerate(order,3):
        label=NAMES[k];row=view.select(label)
        assert row.statement==uid(f"3-{i}-1",tag)
        assert row.seen==patterns[k].count("참") and row.issued==len(patterns[k].split(","))
        approved=dict(snapshot=view.snapshot,confirmed_id=row.statement,confirmed_label=label,whole_statement=True,new=4)
        data=view.candidate(**approved)
        sub=w/label;sub.mkdir()
        independent=packed(sub,tag,demo(n,order,templates=patterns,replace=(i,4)))
        assert data==independent.read_bytes()
        args=[row.statement,str(row.pc),view.target,view.formal,"3","4"]
        for j,tool in enumerate((FRESH,STRESS)):
            out=w/f"compare{i}-{j}.ons"
            ok(tool,"replace-task-int",p,params["revision"],out,*args)
            assert out.read_bytes()==data
        # Older structural path, ordinal zero here because the statement has a single call.
        legacy=w/f"legacy{i}.ons"
        ok(EXE,"replace-arg-int",p,params["revision"],legacy,row.statement,"0",view.formal,"3","4")
        assert legacy.read_bytes()==data
        b=w/f"after{i}.obc";ok(TOOL,"build",independent,b)
        v=parsed(ok(TOOL,"audit-tasks",b,"--events","--responsibility"),b)
        assert v.end["value"]==f"성공({before+row.seen})" and v.end["reads"]==log.end["reads"]
        edits[label]=dict(pick=i-2,statement=row.statement,command=["replace-task-int",params["revision"],*args],
                          revision=json.loads(data)["revision"],candidate=sha(data),image=digest(b),answer=v.end["value"],
                          reads=row.seen,issued=row.issued)
    return dict(package=digest(p),context=params,snapshot=view.snapshot,menu=table,edits=edits,
                compact=ok(TOOL,"show",p,"--lang","ko","--compact").decode().strip(),before=log.end["value"])

def negative(root):
    w=root/"neg";p,_,raw,log,params=open_case(w,"neg",demo())
    view=review(TOOL,p,raw,**params);row=view.select("일부")
    settings=dict(snapshot=view.snapshot,confirmed_id=row.statement,confirmed_label="일부",whole_statement=True,new=4)
    for k,value in [("snapshot","0"*64),("confirmed_id",view.select("없음").statement),("whole_statement",False),
                    ("whole_statement",1),("confirmed_label","없음"),("confirmed_label",None),("new",True),("new",3),("new",-1)]:
        refuse(view.candidate,**{**settings,k:value})
    for k,value in [("revision","a"*64),("image","0"*64),("stamp","0"*64),("formal","잘못"),("old",True),("target","반영")]:
        refuse(review,TOOL,p,raw,**{**params,k:value})
    original=p.read_bytes();p.write_bytes(original+b" ")
    refuse(view.candidate,**settings)
    p.write_bytes(original)
    duplicate,_,buf,_,opts=open_case(root/"multiple","multiple",demo(order=(1,1,2)))
    many=review(TOOL,duplicate,buf,**opts);refuse(many.select,"일부");refuse(many.select,"없음")
    dynamic,_,buf,_,opts=open_case(root/"computed","computed",demo(arg="2+1"))
    refuse(review,TOOL,dynamic,buf,**opts)
    dest=w/"blocked.ons"
    command=[params["revision"],dest,row.statement,str(row.pc),view.target,view.formal,"3","4"]
    errors=[]
    for i,value in [(0,"0"*64),(2,"2-3-1"),(3,"-1"),(3,"0"),(3,str(row.pc+1)),(4,view.formal),
                    (5,view.target),(6,"2"),(7,"3"),(7,"4.5")]:
        args=command.copy();args[i]=value
        r=execute(TOOL,"replace-task-int",p,*args)
        assert r.returncode and not r.stdout and not dest.exists(),(i,value,r.stdout)
        errors.append([i,next(k for k in r.stderr.decode().split() if k.startswith("E_")).rstrip(":")])
    dest.write_bytes(b"already exists")
    r=execute(TOOL,"replace-task-int",p,*command)
    assert r.returncode and dest.read_bytes()==b"already exists" and p.read_bytes()==original
    return dict(native=errors,existingPreserved=True,guards=19)

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);data={str(n):generate(w/str(n),n) for n in SIZES}
        neg=negative(w)
    save("launch",dict(toolSha256=tools(),cases=data,negative=neg))
    print("PASS nine verified candidates",neg)
if __name__=="__main__":main()
