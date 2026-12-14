"""Scope ownership and completion semantics at the public CLI boundary."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from source_fixture import pin
from test_tasks import WORK

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1] if len(sys.argv)>1 else ROOT/"build/omnis.exe").resolve()
EXAMPLE = ROOT/"examples/tasks/화면닫기.omni"
START = "task.start_error"
TICKET = "task<integer,task.start_error>"
WAIT = "result<integer,task_reason<task.start_error>>"
ISSUES = "option<list<task.issue>>"

def cli(*args, error=None):
    proc = subprocess.run([EXE,*args], capture_output=True, encoding="utf8",
                          env=dict(os.environ,PATH=""),timeout=30)
    if error:
        assert proc.returncode and error in proc.stderr,(args,proc.stdout,proc.stderr)
    else:
        assert proc.returncode==0,(args,proc.stderr)
    return proc.stdout.strip()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def func(path,name,typ,statements):
    lines=[f"{path} function {name}",f"{path}-1 output {typ}"]
    for i,s in enumerate(statements,2):
        lines.append(f"{path}-{i} {s}".replace("@",f"{path}-{i}"))
    return "\n".join(lines)+"\n"

def handle_wait(var,on_failure,on_success=None):
    return (f"대조 값:task.wait({var})\n@-1 경우 패턴:실패(cause)\n@-1-1 return "+on_failure+
            "\n@-2 경우 패턴:성공(value0)\n@-2-1 return "+(on_success or on_failure))

def verify_ownership(trace):
    """Reconstruct membership from the actor that started each task."""
    owners={}; scopes=set(); closed=set(); ended=set(); cancelled=set()
    terminal={"done","failed","cancelled","resource","child-failed"}
    for event in trace[:-1]:
        action=event["event"]; actor=event["actor"]; child=event["ticket"]
        if action=="start":
            assert child not in owners and actor not in ended|cancelled
            owners[child]=actor if actor in scopes else owners.get(actor,0)
        elif action=="scope-open":
            assert child in owners and actor==owners[child] and child not in scopes
            scopes.add(child)
        elif action=="scope-close":
            assert child in scopes and child not in closed
            closed.add(child)
        elif action=="cancel":
            assert child not in ended|cancelled
            cancelled.add(child)
        elif action in terminal:
            assert child in owners and child not in ended
            if child in scopes:
                assert child in closed and all(other in ended for other,owner in owners.items() if owner==child)
            if action=="cancelled": assert child in cancelled
            ended.add(child)
        elif action in ("park","read"):
            assert ((child in ended)==(action=="read")) and actor not in ended
        else:
            raise AssertionError(event)
    assert ended==set(owners) and trace[-1]["started"]==len(owners)

def main(tmp):
    cases={}
    def check(name,source,want):
        base=tmp/name; base.mkdir()
        raw=base/"program.omni"; raw.write_text(source,encoding="utf8")
        stable=base/"stable.omni"; stable.write_bytes(pin(source,"scope/"+name,0,True).encode())
        package=base/"program.ons"; image=base/"program.obc"
        cli("pack",package,stable);cli("build",package,image);cli("check",image)
        assert image.read_bytes()[8]==9
        for action,path in [("run",raw),("run-ir",raw),("run",package),("run",image)]:
            assert cli(action,path)==want,(name,action,path,cli(action,path),want)
        traces=[[json.loads(row) for row in cli("trace-tasks",p).splitlines()] for p in (raw,package,image)]
        assert traces[0]==traces[1]==traces[2] and traces[0][-1]["value"]==want,name
        revisions=[json.loads(row) for row in cli("run-revisions","주함수" if name.startswith("screen") else "main",raw,raw).splitlines()]
        assert revisions[-1]["reused"]>0 and all(r["value"]==want for r in revisions)
        verify_ownership(traces[0])
        events=[(r["event"],r.get("ticket")) for r in traces[0]]
        terminals=[n for e,n in events if e in ("done","failed","cancelled","resource","child-failed")]
        assert len(set(terminals))==len(terminals)==traces[0][-1]["started"]
        cases[name]={"value":want,"source_sha256":digest(source.encode()),"image_sha256":digest(image.read_bytes()),"trace":traces[0]}
        return events

    screen=EXAMPLE.read_text(encoding="utf8")
    fail=check("screen-close",screen,'성공(실패(실행실패("화면 닫힘")))')
    assert fail.index(("cancel",3))<fail.index(("cancelled",3))<fail.index(("failed",2))<fail.index(("done",1))
    ok=check("screen-stay",screen.replace("닫힘:참","닫힘:거짓"),"성공(성공(9))")
    assert ok.index(("done",3))<ok.index(("done",2)) and ("done",1) in ok

    faults=(func(1,"badtext","result<integer,text>",['return err("원인")'])+
            func(2,"badnum","result<integer,integer>",["return err(31)"]))
    group=func(3,"branch","result<integer,task.start_error>",[
        "const x value:propagate(task.start(badtext()))","const y value:propagate(task.start(badnum()))","return ok(9)"])
    start="const g value:propagate(task.scope(branch()))"
    def entry(typ,lines):
        return func(4,"main",f"result<{typ},{START}>",lines)
    missing=check("unobserved",faults+group+entry(WAIT,[start,"return ok(task.wait(g))"]),
                  "성공(실패(작업중단(하위작업실패)))")
    assert ("child-failed",1) in missing
    report='성공(있음([작업문제(2, 실행실패("원인")), 작업문제(3, 실행실패(31))]))'
    report_src=faults+group+entry(ISSUES,[start,handle_wait("g","ok(task.issues(g))")])
    check("heterogeneous-report",report_src,report)
    check("pending-report",faults+group+entry(ISSUES,[start,"return ok(task.issues(g))"]),"성공(없음)")

    def query(result_type,lookup,fallback):
        picker=(f"5 function lookup\n5-1 input found type:{ISSUES}\n5-2 output {result_type}\n"
                "5-3 대조 값:found\n5-3-1 경우 패턴:없음\n5-3-1-1 return "+fallback+
                "\n5-3-2 경우 패턴:있음(items)\n5-3-2-1 대조 값:list.at(items,1)\n"
                "5-3-2-1-1 경우 패턴:없음\n5-3-2-1-1-1 return "+fallback+
                "\n5-3-2-1-2 경우 패턴:있음(c)\n5-3-2-1-2-1 return "+lookup+"\n")
        return picker+entry(result_type,[start,handle_wait("g","ok(lookup(found:task.issues(g)))")])
    for typ,expected in [("text",'있음(실행실패("원인"))'),("integer","없음")]:
        out=f"option<task_reason<{typ}>>"
        check("typed-"+typ,faults+group+query(out,f"task.reason<{typ}>(c)",out+".none()"),"성공("+expected+")")
    check("ticket-id",faults+group+query("integer","task.issue_id(c)","0"),"성공(2)")
    indicator="대조 값:task.wait(g)\n@-1 경우 패턴:실패(작업중단(s))\n@-1-1 return ok(task.child_failed(s))\n@-2 경우 패턴:실패(실행실패(e))\n@-2-1 return ok(false)\n@-3 경우 패턴:성공(v)\n@-3-1 return ok(false)"
    check("query-stop-kind",faults+group+entry("boolean",[start,indicator]),"성공(참)")

    recovery=func(3,"branch","result<integer,task.start_error>",[
        "const x value:propagate(task.start(badtext()))",handle_wait("x","ok(8)","ok(7)")])
    check("observed",faults+recovery+entry(WAIT,[start,"return ok(task.wait(g))"]),"성공(성공(8))")
    check("observed-report",faults+recovery+entry(ISSUES,[start,handle_wait("g","ok(task.issues(g))")]),
          '성공(있음([작업문제(2, 실행실패("원인"))]))')

    # The grandchild is created by a plain helper, which can outlive the
    # body's return. It still belongs to the nearest explicit scope.
    helper=func(2,"helper","result<integer,task.start_error>",["const h value:propagate(task.start(work(n:250)))","return ok(8)"])
    normal=func(3,"branch","result<integer,task.start_error>",["const h value:propagate(task.start(helper()))","return ok(9)"])
    inherited=check("inherited",WORK+helper+normal+entry(WAIT,[start,"return ok(task.wait(g))"]),"성공(성공(9))")
    assert inherited.index(("done",2))<inherited.index(("done",3))<inherited.index(("done",1))
    nested=normal.replace("task.start(helper())","task.scope(helper())")
    transitive=check("nested",WORK+helper+nested+entry(WAIT,[start,"return ok(task.wait(g))"]),"성공(성공(9))")
    assert transitive.index(("done",3))<transitive.index(("done",2))<transitive.index(("done",1))
    gap=[f"const a{k} value:{k}" for k in range(40)]
    stop=check("cancel-draining",WORK+helper+nested+entry(WAIT,[start,*gap,"const changed value:task.cancel(g)","return ok(task.wait(g))"]),
               "성공(실패(작업중단(취소)))")
    assert stop.index(("scope-close",1))<stop.index(("cancel",1)) and stop.index(("cancelled",3))<stop.index(("cancelled",2))<stop.index(("cancelled",1))
    budget=normal.replace("task.start(helper())","task.scope(helper(),0)")
    check("resource",WORK+helper+budget+entry(ISSUES,[start,handle_wait("g","ok(task.issues(g))")]),
          "성공(있음([작업문제(2, 작업중단(자원중단))]))")
    out="option<task_reason<text>>"
    check("erased-stop",WORK+helper+budget+query(out,"task.reason<text>(c)",out+".none()"),
          "성공(있음(작업중단(자원중단)))")

    # Type selected by a nominal declaration must retain that declaration's
    # identity through packaging, even if an unrelated type has the same fields.
    record="6 record Bug\n6-1 field code type:integer\n7 record Other\n7-1 field code type:integer\n"
    for name,ret in [("Bug","있음(실행실패(Bug(code: 31)))"),("Other","없음")]:
        typ=f"option<task_reason<{name}>>"
        problem=func(1,"badtext","result<integer,Bug>",["return err(Bug(code:31))"])+func(2,"badnum","result<integer,integer>",["return err(17)"])
        check("nominal-"+name,record+problem+group+query(typ,f"task.reason<{name}>(c)",typ+".none()"),"성공("+ret+")")

    nested_errors=group.replace("3 function branch","3 function interior")
    outer=func(8,"branch","result<integer,task.start_error>",[
        "const inner value:propagate(task.scope(interior()))","return ok(5)"])
    check("nested-report",faults+nested_errors+outer+query(ISSUES,"task.issues(c)",ISSUES+".none()"),
          '성공(있음([작업문제(3, 실행실패("원인")), 작업문제(4, 실행실패(31))]))')
    own_failure=func(3,"branch","result<integer,task.start_error>",[
        "const child value:propagate(task.start(work(n:250)))",
        "const refused value:propagate(task.start(work(n:3),-1))","return ok(0)"])
    check("own-failure-report",WORK+own_failure+entry(ISSUES,[start,handle_wait("g","ok(task.issues(g))")]),
          "성공(있음([작업문제(2, 작업중단(취소))]))")
    interrupted=func(3,"branch","result<integer,task.start_error>",[
        "const h value:propagate(task.start(work(n:250)))",*gap,"return ok(1)"])
    limited=check("budget-with-child",WORK+interrupted+entry(WAIT,[
        "const g value:propagate(task.scope(branch(),48))","return ok(task.wait(g))"]),
        "성공(실패(작업중단(자원중단)))")
    assert limited.index(("cancelled",2))<limited.index(("resource",1))
    check("empty-report",WORK+func(3,"branch","result<integer,task.start_error>",["return ok(4)"])+
          entry(ISSUES,[start,handle_wait("g","ok(task.issues(g))")]),"성공(있음([]))")

    # The scope keeps only terminal failures. Dropping tickets and reusing
    # more than 64 slots still preserves every independent failure.
    many=func(3,"branch","result<integer,task.start_error>",[
        "loop mode:times count:90\n@-1 const h value:propagate(task.start(badtext()))\n"
        "@-2 대조 값:task.wait(h)\n@-2-1 경우 패턴:성공(x)\n@-2-1-1 continue\n"
        "@-2-2 경우 패턴:실패(e)\n@-2-2-1 continue","return ok(9)"])
    count="대조 값:task.issues(g)\n@-1 경우 패턴:없음\n@-1-1 return 0\n@-2 경우 패턴:있음(items)\n@-2-1 return list.length(items)"
    counter=("5 function total\n5-1 input g type:"+TICKET+"\n5-2 output integer\n5-3 "+count.replace("@","5-3")+"\n")
    check("retained-90",faults+many+counter+entry("integer",[start,handle_wait("g","ok(total(g:g))")]),"성공(90)")

    late_actor=("5 function stopit\n5-1 input g type:"+TICKET+"\n5-2 output result<boolean,text>\n5-3 return ok(task.cancel(g))\n")
    late=check("preserve-body-error",WORK+own_failure+late_actor+entry("result<boolean,task_reason<text>>",[
        start,"const canceller value:propagate(task.start(stopit(g:g)))","return ok(task.wait(canceller))"]),
        "성공(성공(거짓))")
    assert ("failed",1) in late and ("cancel",1) not in late
    for expr,diagnostic in [("task.scope(2)","E_TASK_TYPE"),("task.issues(1)","E_TASK_TYPE"),
                            ("task.reason<text>(1)","E_TASK_TYPE"),("task.issue_id(1)","E_TASK_TYPE"),
                            ("task.child_failed(true)","E_TASK_TYPE")]:
        src=tmp/"wrong.omni";src.write_text(func(1,"main","integer",["return "+expr]),encoding="utf8")
        cli("check",src,error=diagnostic)

    # Six marked views must round-trip the typed selector and issue identity.
    p=tmp/"nominal-Bug/program.ons"; views={}
    for lang in ("ko","en","both"):
        for style in ("compact","explicit"):
            view=tmp/f"{lang}-{style}.omni"; again=view.with_suffix(".ons")
            cli("unpack",p,view,"--lang",lang,"--"+style);cli("pack",again,view)
            assert again.read_bytes()==p.read_bytes() and cli("run",view)==cases["nominal-Bug"]["value"]
            views[lang+"-"+style]=digest(view.read_bytes())

    original=json.loads(p.read_bytes())
    record=next(n for n in original["nodes"] if n["kind"]=="record" and n["attributes"].get("name")=="Bug")
    renamed=tmp/"renamed.ons"; cli("rename",p,record["id"],"상태오류",renamed)
    updated=json.loads(renamed.read_bytes())
    assert [n["id"] for n in original["nodes"]]==[n["id"] for n in updated["nodes"]]
    assert cli("run",renamed)=='성공(있음(실행실패(상태오류(code: 31))))'

    # Qualified operations do not reserve either spelling as a free name.
    legacy=tmp/"names.omni"; ids=tmp/"names.ons"; shown=tmp/"names-ko.omni"
    legacy.write_text("1 function reason\n1-1 input 사유 type:integer\n1-2 output integer\n1-3 return 사유+1\n"
                      "2 function 구역\n2-1 input scope type:integer\n2-2 output integer\n2-3 return reason(사유:scope)\n"
                      "3 function main\n3-1 output integer\n3-2 return 구역(scope:8)\n",encoding="utf8")
    cli("pack",ids,legacy);cli("unpack",ids,shown,"--lang","ko","--compact")
    rendered=shown.read_text(encoding="utf8")
    assert cli("run",legacy)==cli("run",shown)=="9"
    assert all(name in rendered and chr(96)+name+chr(96) not in rendered for name in ("reason","사유","scope","구역"))

    for f,version,error in [(tmp/"unobserved/program.obc",8,"E_OBC"),(ROOT/"output/seed-0.21-2026-12-07/저녁준비.obc",9,"E_OBC")]:
        body=bytearray(f.read_bytes()[:-64]);body[8]=version
        wrong=tmp/"invalid.obc";wrong.write_bytes(body+digest(body).encode())
        cli("check",wrong,error=error)
    return dict(passed=True,executable_sha256=digest(EXE.read_bytes()),cases=cases,views=views)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=main(Path(folder))
    EXE.with_name(EXE.stem+"-scopes.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(report["cases"]),"scope programs and",len(report["views"]),"views")
