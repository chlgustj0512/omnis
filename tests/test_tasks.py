"""Check language-visible task results and execution order at the CLI boundary."""
from pathlib import Path
import hashlib, itertools, json, os, subprocess, sys, tempfile
from source_fixture import pin

ROOT=Path(__file__).resolve().parents[1]
EXE=Path(sys.argv[1] if len(sys.argv)>1 else ROOT/"build/omnis.exe").resolve()
def sha(data): return hashlib.sha256(data).hexdigest()
def cli(*args,error=None):
    p=subprocess.run([EXE,*args],capture_output=True,encoding="utf8",timeout=40,env=dict(os.environ,PATH=""))
    if error:
        assert p.returncode!=0 and error in p.stderr,(args,error,p)
    else: assert p.returncode==0,(args,p.stderr,p.stdout)
    return p.stdout.strip()
DINNER=ROOT/"examples/tasks/저녁준비.omni"
WORK="""1 function work
1-1 input n type:integer
1-2 output result<integer,text>
1-3 var k type:integer value:n
1-4 loop mode:while test:(k > 0)
1-4-1 set target:k value:k - 1
1-5 return ok(n)
"""
BAD="""2 function bad
2-1 output result<integer,text>
2-2 return err("잘못된 양")
"""
TICKET="task<integer,text>"
OFFER="result<"+TICKET+",task.start_error>"
WAIT="result<integer,task_reason<text>>"
COMBINED="result<"+WAIT+",task.start_error>"
def entry(t,lines):
    return "3 function main\n3-1 output "+t+"\n"+"\n".join(f"3-{i} {line}" for i,line in enumerate(lines,2))+"\n"
def main(tmp):
    results={}
    def replay(name,src,want):
        folder=tmp/name;folder.mkdir()
        s=folder/"case.omni"; p=folder/"case.ons"; b=folder/"case.obc"; dump=folder/"view.omni"
        s.write_text(src,encoding="utf8")
        for mode in ("run","run-ir"): assert cli(mode,s)==want,name
        pinned=folder/"pinned.omni"
        pinned.write_bytes(pin(src,"task-case-"+name,0,True).encode("utf8"))
        cli("pack",p,pinned);cli("build",p,b);cli("check",b); other=folder/"again.obc"; cli("build",p,other); assert b.read_bytes()==other.read_bytes()
        assert cli("run",p)==cli("run",b)==want,name
        assert b.read_bytes()[8]==8
        if name=="dinner":
            body=bytearray(b.read_bytes()[:-64]); body[8]=7
            invalid=folder/"wrong-version.obc"; invalid.write_bytes(body+sha(body).encode())
            cli("check",invalid,error="E_OBC")
        traces=[list(map(json.loads,cli("trace-tasks",f).splitlines())) for f in (s,p,b)]
        assert traces[0]==traces[1]==traces[2] and traces[0][-1]["value"]==want
        trace=traces[0]
        runs=[json.loads(v) for v in cli("run-revisions","주함수" if name=="dinner" else "main",s,s).splitlines()]
        assert runs[0]["value"]==runs[1]["value"]==want and runs[1]["reused"]>0
        results[name]={"value":want,"sha256":sha(src.encode()),"trace":trace,"obc":sha(b.read_bytes())}
        return trace
    dinner=DINNER.read_text(encoding="utf8")
    r=replay("dinner",dinner,"성공(성공(13))")
    assert [e["event"] for e in r[:2]]==["start","start"]
    assert r[-1]["peak"]==2 and r[-1]["waits"]>0
    assert [(e["event"],e["ticket"]) for e in r if e["event"] in ("read","done")]==[("done",1),("read",1),("done",2),("read",2)]
    offer="propagate(task.start(work(n:20)))"
    r=replay("cached",WORK+entry(COMBINED,["const h value:"+offer,"const a value:task.wait(h)",
               "대조 값:a\n3-4-1 경우 패턴:실패(e)\n3-4-1-1 반환 성공(result<integer,task_reason<text>>.err(e))\n3-4-2 경우 패턴:성공(v)\n3-4-2-1 반환 성공(task.wait(h))"]),"성공(성공(20))")
    assert [e["event"] for e in r].count("done")==1 and [e["event"] for e in r].count("read")==2
    r=replay("bad",WORK+BAD+entry(COMBINED,["const h value:propagate(task.start(bad()))","return ok(task.wait(h))"]),'성공(실패(실행실패("잘못된 양")))')
    assert any(e["event"]=="failed" for e in r)
    for budget,expect in [(-1,"실패(잘못된예산)"),(0,"성공(실패(작업중단(자원중단)))"),(12,"성공(실패(작업중단(자원중단)))"),
                          (2**40,"실패(잘못된예산)")]:
        r=replay("budget"+str(budget),WORK+entry(COMBINED,[f"const h value:propagate(task.start(work(n:50),{budget}))","return ok(task.wait(h))"]),expect)
        assert r[-1]["started"]==int(0<=budget<2**32)
    for cancel in (True,False):
        src=WORK+entry("result<text,task.start_error>",[
            "const h value:propagate(task.start(work(n:200),"+("100000" if cancel else "0")+"))",
            "const accepted value:task.cancel(h)" if cancel else "const accepted value:false",
            """대조 값:task.wait(h)
3-4-1 경우 패턴:실패(실행실패(e))
3-4-1-1 return ok(e)
3-4-2 경우 패턴:실패(작업중단(why))
3-4-2-1 if task.cancelled(why)
3-4-2-1-1 then
3-4-2-1-1-1 return ok("취소")
3-4-2-1-2 else
3-4-2-1-2-1 return ok("자원")
3-4-3 경우 패턴:성공(v)
3-4-3-1 return ok("완료")"""])
        replay("stop"+str(cancel),src,'성공("'+("취소" if cancel else "자원")+'")')
    # Two tasks wait on the same third task. Its result must survive
    # collections, re-reads, nested calls, and scheduling a different worker.
    shared=WORK+"""2 function watcher
2-1 input h type:task<integer,text>
2-2 output result<integer,task_reason<text>>
2-3 return task.wait(h)
"""+entry("result<integer,task.start_error>",[
        "const h value:propagate(task.start(work(n:300)))",
        "const a value:propagate(task.start(watcher(h:h)))",
        "const b value:propagate(task.start(watcher(h:h)))",
        """대조 값:task.wait(a)
3-5-1 경우 패턴:실패(x)
3-5-1-1 return ok(0)
3-5-2 경우 패턴:성공(x)
3-5-2-1 대조 값:task.wait(b)
3-5-2-1-1 경우 패턴:실패(y)
3-5-2-1-1-1 return ok(0)
3-5-2-1-2 경우 패턴:성공(y)
3-5-2-1-2-1 return ok(x+y)"""])
    r=replay("waiters",shared,"성공(600)")
    assert {e["actor"] for e in r if e["event"]=="park" and e["ticket"]==1}=={2,3}
    # Fill the active table, then explicitly return the next admission error.
    r=replay("capacity",WORK+entry("result<integer,task.start_error>",
        [f"const h{i} value:propagate(task.start(work(n:1000000)))" for i in range(65)]+["return ok(7)"]),"실패(시작공간부족)")
    assert r[-1]["peak"]==r[-1]["started"]==64 and sum(e["event"]=="cancelled" for e in r)==64
    # After root success, finalization can collect memory. Preserve its
    # returned dynamically allocated collection and all pending arguments.
    vals="list<integer>"
    src=WORK+entry("result<"+vals+",task.start_error>",["const h value:"+offer,"return ok([11,22,33])"])
    replay("root-value",src,"성공([11, 22, 33])")
    # Completed machines release their active slots.
    src=WORK+entry("result<integer,task.start_error>",["var s type:integer value:0",
        """loop mode:times count:75
3-3-1 const h value:propagate(task.start(work(n:1)))
3-3-2 대조 값:task.wait(h)
3-3-2-1 경우 패턴:성공(v)
3-3-2-1-1 set target:s value:s+v
3-3-2-2 경우 패턴:실패(e)
3-3-2-2-1 return ok(0)""","return ok(s)"])
    r=replay("reuse",src,"성공(75)"); assert r[-1]["started"]==75 and r[-1]["peak"]==1
    deep="""1 function recur
1-1 input n type:integer
1-2 output result<integer,text>
1-3 return recur(n:n+1)
"""
    replay("depth",deep+entry(COMBINED,["const h value:propagate(task.start(recur(n:0)))",
                                       "return ok(task.wait(h))"]),"성공(실패(작업중단(자원중단)))")
    src=WORK+entry("result<boolean,task.start_error>",["const h value:"+offer,
      """대조 값:task.wait(h)
3-3-1 경우 패턴:성공(v)
3-3-1-1 return ok(task.cancel(h))
3-3-2 경우 패턴:실패(e)
3-3-2-1 return ok(true)"""])
    replay("cancel-finished",src,"성공(거짓)")
    ls="list<integer>"
    src="""1 function make
1-1 input a type:integer
1-2 input b type:integer
1-3 output result<list<integer>,text>
1-4 return ok([a,b,a+b])
"""+entry("result<result<"+ls+",task_reason<text>>,task.start_error>",[
      "const h value:propagate(task.start(make(b:17,a:4)))","return ok(task.wait(h))"])
    replay("named-collection",src,"성공(성공([4, 17, 21]))")
    chain="""1 function chain
1-1 input n type:integer
1-2 output result<integer,task.start_error>
1-3 if (n > 0)
1-3-1 then
1-3-1-1 const child value:propagate(task.start(chain(n:n-1)))
1-3-1-2 return ok(n)
1-3-2 else
1-3-2-1 return ok(0)
"""
    src=chain+entry("result<integer,task.start_error>",[
        "const first value:propagate(task.start(chain(n:40)))",
        *(f"const var{i} value:{i}" for i in range(28)),
        "const marker value:propagate(task.start(chain(n:0)))","return ok(7)"])
    r=replay("round-fairness",src,"성공(7)")
    marker=[i for i,e in enumerate(r) if e["event"]=="start" and e["actor"]==0][1]
    children=sum(e["event"]=="start" and e["actor"]!=0 for e in r[:marker])
    assert 0<children<40 and r[-1]["started"]==42,(children,r)
    views={}
    for lang,style in itertools.product(("en","ko","both"),("--compact","--explicit")):
        path=tmp/(lang+style+".omni");p=tmp/"dinner/case.ons"; target=path.with_suffix(".ons")
        cli("unpack",p,path,"--lang",lang,style)
        cli("pack",target,path)
        assert target.read_bytes()==p.read_bytes() and cli("run",path)=="성공(성공(13))"
        views[lang+style]=sha(path.read_bytes())
    pending="""1 function relay
1-1 input value0 type:result<integer,text>
1-2 output result<integer,text>
1-3 return value0
"""
    invalid=tmp/"pending.omni"
    for lines in [
            ['return task.start(relay(value0:result<integer,text>.err("pending")))'],
            ['const old value:result<integer,text>.err("pending")','return task.start(relay(value0:old))']]:
        invalid.write_text(pending+entry(OFFER,lines),encoding="utf8")
        cli("check",invalid,error="E_UNHANDLED")
    for t,expr,error in [("integer","task.wait(1)","E_TASK_TYPE"),("integer","task.start(2)","E_TASK_TYPE"),
                         ("integer","task.start(work(n:5))","E_TYPE"),
                         (COMBINED,"ok(task.wait(task.start(work(n:1))))","E_TASK_TYPE")]:
        s=tmp/"invalid.omni";s.write_text(WORK+entry(t,["return "+expr]),encoding="utf8")
        cli("check",s,error=error)
    return dict(passed=True,executable_sha256=sha(EXE.read_bytes()),cases=results,views=views)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder: report=main(Path(folder))
    EXE.with_name(EXE.stem+"-tasks.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(report["cases"]),"programs and",len(report["views"]),"views")
