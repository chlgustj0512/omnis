"""A saturated scan must not clear another launch, nor certify pending paths."""
import isolation_release as release
from test_build_routes import (ROOT,TOOL,packed,ok,execute,digest,json,entry,BAD,Path,
                               tempfile,start,denied,walk,simple,tools,check_one,save,read)
from isolation_release import previous,PRIOR,OUT
DEMO=ROOT/"tests/분리검사.omni"

def expensive(path,n=128):
    return f"loop mode:times count:{n}\n{path}-1 loop mode:times count:128\n{path}-1-1 const local value:1"
def match(expr,path):
    return f"대조 값:{expr}\n{path}-1 경우 패턴:성공(value1)\n{path}-2 경우 패턴:실패(cause1)"
def worker(body="",n=128):
    return "4 function heavy\n4-1 output result<integer,text>\n4-2 "+expensive("4-2",n)+"\n"+body+("4-4" if body else "4-3")+" return ok(1)\n"

helper="""5 function relay
5-1 output result<task<integer,text>,task.start_error>
5-2 return task.start(bad())
"""
issue="const y value:propagate(task.start(heavy()))"
done="return ok(3)"
extra=start.replace(" x "," z ")
def examples(n=128):
    tests={}
    def add(k,defs,body,expect,run=True):
        tests[k]=BAD+defs+entry(simple,body),expect.split(),run
    # A worker may saturate even after the parent's definite exit.
    for label,word in [("start","start"),("scope","scope")]:
        for suffix,after,end in [("Drop",[done],"drop"),("Wait",[walk("x","3-5"),done],"wait"),
                                 ("Denied",[denied,done],"refused")]:
            add(label+suffix,worker(n=n),[issue.replace(".start",".{}".format(word)),walk("y","3-3"),
                  *([] if suffix=="Denied" else [start]),*after],"wait "+end)
    for name,word in (("late","start"),("group","scope")):
        add(name,"",[start,walk("x","3-3"),expensive("3-4",n),extra.replace(".start","."+word),done],"wait review")
    add("delayedWait","",[start,expensive("3-3",n),walk("x","3-4"),done],"review")
    add("backEdge","",["loop mode:times count:2\n3-2-1 "+start+"\n3-2-2 "+walk("x","3-2-2")+
                       "\n3-2-3 "+expensive("3-2-3",n),done],"review")
    add("deadBefore","",["loop mode:times count:0\n3-2-1 "+start,expensive("3-3",n),extra,done],"review")
    add("callReturn",worker(n=n),[start,walk("x","3-3"),match("heavy()","3-4"),extra,done],"wait review")
    nested="6 function outer\n6-1 output result<integer,text>\n6-2 return heavy()\n"
    add("outerReturn",worker(n=n)+nested,[start,walk("x","3-3"),match("outer()","3-4"),extra,done],"wait review")
    add("pendingWorker","",[issue,walk("y","3-3"),expensive("3-4",n),done],"wait review")
    src,want,run=tests["pendingWorker"]
    tests["pendingWorker"]=src+"""4 function heavy
4-1 output result<integer,text>
4-2 대조 값:task.start(bad())
4-2-1 경우 패턴:성공(h)
4-2-2 경우 패턴:실패(e)
4-3 return ok(1)
""",want,run
    # A shared launch in relay may still have another caller.
    add("shared",worker("4-3 "+match("relay()","4-3")+"\n",n)+helper,
        [issue,walk("y","3-3"),"const x value:propagate(relay())",walk("x","3-5"),done],"wait review")
    add("unshared",worker(n=n)+helper,[issue,walk("y","3-3"),"const x value:propagate(relay())",walk("x","3-5"),done],"wait wait")
    recur="4 function heavy\n4-1 output result<integer,text>\n4-2 return heavy()\n"
    add("depth",recur,[issue,walk("y","3-3"),start,done],"wait drop",False)
    add("depthReturn",recur,[start,walk("x","3-3"),match("heavy()","3-4"),extra,done],"wait review",False)
    # The true branch runs first in the scanner. Its sibling remains on the queue.
    for name,a,b,out in (("pendingArm",expensive("3-4-1-1",n),extra,"wait review"),
                         ("rejoin",extra,expensive("3-4-2-1",n),"wait review")):
        body="조건 값:flag\n3-4-1 참일때\n3-4-1-1 "+a+"\n3-4-2 거짓일때\n3-4-2-1 "+b
        src=entry(simple,[start,walk("x","3-3"),body,done])
        for j in range(5,0,-1):src=src.replace(f"\n3-{j}",f"\n3-{j+1}")
        tests[name]=BAD+src.replace("3-2 output","3-1 input flag type:boolean\n3-2 output"),out.split(),False
    # Unlike rejoin, no pending match on a prior wait can re-enter this arm.
    for swap,name,want in [(False,"finishedArm","drop"),(True,"unseenArm","review")]:
        a,b=(expensive("3-3-1-1",n),extra) if swap else (extra,expensive("3-3-2-1",n))
        src=f"""3 function main
3-1 input flag type:boolean
3-2 output {simple}
3-3 조건 값:flag
3-3-1 참일때
3-3-1-1 {a}
3-3-2 거짓일때
3-3-2-1 {b}
3-4 {done}
"""
        tests[name]=BAD+src,[want],False
    return tests

def labels(report):return [r["status"] for r in report["sites"]]

def verify(rows):
    assert set(rows)==set(examples())
    for name,(src,want,run) in examples().items():
        row=rows[name];flow=row["flow"];before=row["before"]
        assert not flow["scanComplete"] and not before["scanComplete"],name
        assert flow["scanStates"]==before["scanStates"] and flow["artifactSha256"]==before["artifactSha256"]
        assert set(labels(before))=={"review"} and labels(flow)==want,name
        assert row["rejected"]==("drop" in want) and ("actual" in row)==run
        for r in row.get("actual",[]):
            if r["site"]["status"]=="wait":assert r["admitted"]==r["readTickets"]
            if r["site"]["status"]=="drop":assert r["admitted"] and not r["readTickets"]
    assert rows["depthReturn"]["flow"]["sites"][-1]["reason"]=="call-depth"
    assert rows["startDrop"]["actual"][-1]["admitted"]==1

def collect(w):
    release.setup();old=previous(w);rows={}
    for key,(text,want,run) in examples().items():
        p=packed(w,key,text)
        row=check_one(w,p,key,old,want,run=run)
        if "drop" in want:
            test=w/(key+"-preserve.obc")
            ok(old,"build",p,test,"--reject-dropped")
            before=digest(test)
            r=execute(TOOL,"build",p,test,"--reject-dropped")
            assert r.returncode==2 and b"E_TASK_DROPPED" in r.stderr and digest(test)==before
        rows[key]=row
    verify(rows)
    assert DEMO.read_bytes()==examples()["startDrop"][0].encode()
    return dict(toolSha256=tools(),prior=digest(PRIOR),programs=rows)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data=collect(Path(folder))
    save("isolation",data)
    print("PASS",len(data["programs"]),"partial scans")
