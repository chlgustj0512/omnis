"""Test ownership, revocation and real OS closes through public Omnis entry points."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from source_fixture import pin
from test_files import ROOT, SOURCE, READER, ERROR, digest, fn, proc

RECEIVER="file.receiver"
DATA=ROOT/"examples/files/인사.txt"
DEMO=ROOT/"examples/files/읽기인계.omni"
SRC=[("src",SOURCE)]
DST=("dst",RECEIVER)
OPEN="const r value:propagate(file.open_read(src))"
ACCEPT="const dst value:propagate(file.receive_here())"


def result(value,error=ERROR):
    return f"result<{value},{error}>"


def branches(expr,failed,success):
    """Nest numbered statements while preserving the pattern variable names."""
    lines=[f"대조 값:{expr}"]
    for i,(pattern,body) in enumerate((failed,success),1):
        lines.append(f"@-{i} 경우 패턴:{pattern}")
        for j,statement in enumerate(body,1):
            path=f"@-{i}-{j}"
            lines.append(path+" "+statement.replace("@",path))
    return "\n".join(lines)


def start_wait(call,good):
    return branches("task.scope("+call+")",("실패(deny)",['return err("start failed")']),
                    ("성공(ticket)",[branches("task.wait(ticket)",("실패(why)",['return err("child failed")']),
                                             ("성공(answer)",good))]))


def root(value="text",error="text",args=SRC,body="outer(src:src)"):
    return fn(9,"main",args,result(result(value,f"task_reason<{error}>"),"task.start_error"),
              [f"const ticket value:propagate(task.scope({body}))","return ok(task.wait(ticket))"])


def outer(call,success,before=()):
    return fn(7,"outer",SRC,result("text","text"),[*before,
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),
                 ("성공(dst)",[start_wait(call,success)]))])


def text_ok(s):
    return f'성공(성공("{s}"))'


def leaf(statements,value="text",args=(*SRC,DST)):
    return fn(1,"leaf",args,result(value),statements)


def viable(reader,ok):
    return branches(f"file.byte_at({reader},0)",("실패(e)",["return err(file.error_code(e))"]),
                    ("성공(v)",[branches("v",("없음",['return err("unexpected EOF")']),("있음(b)",[ok]))]))


def programs():
    call="leaf(src:src,dst:dst)"
    echo=["return ok(answer)"]
    collect=outer(call,echo)+root()
    yield "example",DEMO.read_text(encoding="utf8"),"성공(성공(있음(79)))"
    yield "no-scope",fn(1,"main",[],result(RECEIVER),["return file.receive_here()"]),"실패(읽기구역없음)"
    # The stale alias still names a live OS handle. Try both read and move on it.
    alias=leaf([OPEN,"const current value:propagate(file.move_read(r,dst))",
        "const byteValue value:propagate(file.byte_at(current,0))",
        branches("file.byte_at(r,0)",("실패(readWhy)",[
            branches("file.move_read(r,dst)",("실패(moveWhy)",['if file.error_code(readWhy) = "expired"\n@-1 then\n@-1-1 return ok(file.error_code(moveWhy))\n@-2 else\n@-2-1 return ok("unexpected read error")']),
                     ("성공(other)",['return ok("old moved twice")']))]),("성공(oldByte)",['return ok("old remained live")']))])
    yield "revoked-alias",alias+collect,text_ok("expired")
    moved_owner=leaf([OPEN,"const adopted value:propagate(file.move_read(r,dst))",
        branches("file.move_read(adopted,dst)",("실패(why)",["return ok(file.error_code(why))"]),
                 ("성공(wrong)",['return ok("moved by former owner")']))])
    yield "former-owner",moved_owner+collect,text_ok("not_owner")
    # Same-scope and dead receiver rejection leave the original lease live.
    fail_then_read=branches("file.move_read(r,bad)",("실패(why)",[
        "const v value:propagate(file.byte_at(r,0))","return ok(file.error_code(why))"]),
        ("성공(wrong)",['return ok("wrong transfer")']))
    yield "same-owner",leaf([OPEN,"const bad value:propagate(file.receive_here())",fail_then_read])+collect,text_ok("receiver_unavailable")
    retired=fn(1,"retired",[],result(RECEIVER),["return file.receive_here()"])
    holding=fn(3,"test",[*SRC,("bad",RECEIVER)],result("text"),[OPEN,fail_then_read])
    use_retired=fn(7,"outer",SRC,result("text","text"),[start_wait("retired()",[
        branches("test(src:src,bad:answer)",("실패(e)",["return err(file.error_code(e))"]),("성공(v)",["return ok(v)"]))])])
    yield "expired-receiver",retired+holding+use_retired+root(),text_ok("receiver_unavailable")
    # A nested borrower sees the live byte but has no close record to transfer.
    borrow=fn(1,"borrow",[("r",READER),DST],result("text"),[
        "const value0 value:propagate(file.byte_at(r,0))",
        branches("file.move_read(r,dst)",("실패(e)",["return ok(file.error_code(e))"]),("성공(v)",['return ok("unexpected")']))])
    host=fn(7,"outer",SRC,result("text","text"),[
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),("성공(dst)",[
            branches("file.open_read(src)",("실패(e)",["return err(file.error_code(e))"]),
                     ("성공(r)",[start_wait("borrow(r:r,dst:dst)",[viable("r","return ok(answer)")])]))]))])
    yield "borrower",borrow+host+root(),text_ok("not_owner")
    # Two explicit moves through three ancestor scopes; only one kernel handle.
    move=leaf([OPEN,"return file.move_read(r,dst)"],READER)
    returning=fn(7,"outer",SRC,result(READER,"text"),[
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),
                 ("성공(dst)",[start_wait(call,echo)]))])
    after=fn(9,"main",SRC,result("text","text"),[start_wait("outer(src:src)",[
        branches("file.byte_at(answer,0)",("실패(e)",["return ok(file.error_code(e))"]),("성공(b)",['return err("escaped")']))])])
    yield "after-destination",move+returning+after,'성공("expired")'
    # An ordinary task belongs to its nearest scope. Its actor and the owner
    # shown in the transfer event therefore differ.
    inner=fn(3,"session",[*SRC,DST],result(READER,"text"),[start_wait(call,echo).replace("task.scope(","task.start(")])
    yield "ordinary-member",move+inner+outer("session(src:src,dst:dst)",[viable("answer",'return ok("member")')])+root(),text_ok("member")
    mid=fn(4,"middle",[*SRC,("top",RECEIVER)],result(READER,"text"),[
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),("성공(dst)",[
            start_wait(call,[branches("file.move_read(answer,top)",("실패(e)",["return err(file.error_code(e))"]),
                                      ("성공(newReader)",["return ok(newReader)"]))])]))])
    end=outer("middle(src:src,top:dst)",[viable("answer",'return ok("transferred twice")')])
    yield "two-hops",move+mid+end+root(),text_ok("transferred twice")
    # Skip an intermediate explicitly-open group.
    skip=fn(4,"middle",[*SRC,DST],result(READER,"text"),[start_wait(call,echo)])
    yield "ancestor",move+skip+outer("middle(src:src,dst:dst)",[viable("answer",'return ok("grandparent")')])+root(),text_ok("grandparent")
    # Move a record from the middle of the source LIFO stack, between older
    # and newer acquisitions at the destination.
    stack=leaf([OPEN,"const local value:propagate(file.open_read(src))","return file.move_read(r,dst)"],READER)
    added=branches("file.open_read(src)",("실패(e)",["return err(file.error_code(e))"]),
                   ("성공(after)",[viable("answer",'return ok("stack")')]))
    parent=fn(7,"outer",SRC,result("text","text"),[
        branches("file.open_read(src)",("실패(e)",["return err(file.error_code(e))"]),("성공(before)",[
            branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),
                     ("성공(dst)",[start_wait(call,[added])]))]))])
    yield "close-order",stack+parent+root(),text_ok("stack")
    # After admitting 61 callbacks all 64 scheduler slots are occupied.
    noop=fn(5,"noop",[],result("integer","text"),["return ok(1)"])
    fill=branches("task.cleanup(noop())",("실패(e)",['return ok("reservation failed")']),
                  ("성공(a)",["const saved value:a"]))
    full=leaf([OPEN,"loop mode:times count:61\n@-1 "+fill.replace("@","@-1"),
               "const moved value:propagate(file.move_read(r,dst))",'return ok("full")'])
    yield "at-capacity",noop+full+collect,text_ok("full")
    # Receiver body has returned and is waiting for its ordinary children.
    # Read the child's explanation after the parent completes.
    too_late=leaf([OPEN,fail_then_read.replace("r,bad","r,dst")])
    ticket_type="task<text,file.error>"
    launching=fn(7,"outer",SRC,result(ticket_type,"text"),[
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),
                 ("성공(dst)",[branches("task.scope("+call+")",("실패(e)",['return err("start failed")']),
                                        ("성공(late)",["return ok(late)"]))]))])
    ask=fn(9,"main",SRC,result("text","text"),[start_wait("outer(src:src)",[
        branches("task.wait(answer)",("실패(e)",['return err("late failed")']),("성공(v)",["return ok(v)"]))])])
    yield "closing-receiver",too_late+launching+ask,'성공("receiver_unavailable")'
    # A sender can run out of fuel after the transfer and before returning.
    late=leaf([OPEN,"const moved value:propagate(file.move_read(r,dst))",
               *[f"const delay{i} value:{i}" for i in range(35)],'return ok("late")'])
    yield "sender-budget",late+outer(call+",32",echo)+root(),'성공(실패(실행실패("child failed")))'
    cancellation=branches("task.scope("+call+")",("실패(e)",['return err("start failed")']),("성공(child)",[
        *[f"const pause{k} value:{k}" for k in range(14)],"const stopped value:task.cancel(child)",
        branches("task.wait(child)",("실패(e)",['return ok("receiver still running")']),("성공(v)",['return err("sender finished")']))]))
    staying=fn(7,"outer",SRC,result("text","text"),[
        branches("file.receive_here()",("실패(e)",["return err(file.error_code(e))"]),("성공(dst)",[cancellation]))])
    yield "sender-cancel",late+staying+root(),text_ok("receiver still running")
    # Parent cancellation propagates to a child already holding the new generation.
    # The acquired reader still appears once on the cancelling parent's close stack.
    waiting=outer(call,echo)
    cancel=fn(9,"main",SRC,result(result("text","task_reason<text>"),"task.start_error"),[
        "const g value:propagate(task.scope(outer(src:src)))",
        *[f"const delay{i} value:{i}" for i in range(37)],
        "const stopped value:task.cancel(g)","return ok(task.wait(g))"])
    yield "receiver-cancel",late+waiting+cancel,"성공(실패(작업중단(취소)))"


def run(exe,probe):
    results={}; faults={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp)
        for name,source,want in programs():
            folder=work/name
            folder.mkdir()
            raw,pkg,image=[folder/n for n in ("source.omni","package.ons","image.obc")]
            raw.write_bytes(pin(source,"handoff/"+name,0,True).encode())
            args=[] if name=="no-scope" else ["--read-file",DATA]
            proc(exe,"pack",pkg,raw)
            proc(exe,"build",pkg,image)
            assert image.read_bytes()[8]==12
            for operation,file in (("run",raw),("run-ir",raw),("run",pkg),("run",image)):
                value=proc(exe,operation,file,*args).stdout.strip()
                assert value==want,(name,operation,value,want)
            traces=[[json.loads(s) for s in proc(exe,"trace-tasks",f,*args).stdout.splitlines()] for f in (raw,pkg,image)]
            rows=traces[0]
            assert rows==traces[1]==traces[2] and rows[-1]["value"]==want
            opens=[r["ticket"] for r in rows if r["event"]=="file-open"]
            closes=[r["ticket"] for r in rows if r["event"]=="file-close"]
            moves=[(r["from"],r["to"],r["ticket"]) for r in rows if r["event"]=="file-move"]
            assert sorted(opens)==sorted(closes) and len(set(opens))==len(opens)
            def event(tag,ticket):
                return next(i for i,r in enumerate(rows) if r["event"]==tag and r["ticket"]==ticket)
            for sender,receiver,handle in moves:
                assert event("scope-close",sender)<event("file-close",handle)<event("done",handle)
            if name in ("no-scope","same-owner","expired-receiver","borrower","closing-receiver"): assert not moves
            elif name=="two-hops": assert moves==[(3,2,4),(2,1,4)]
            elif name=="ancestor": assert moves==[(3,1,4)]
            elif name=="ordinary-member":
                assert moves==[(2,1,4)] and next(r["actor"] for r in rows if r["event"]=="file-move")==3
            elif name=="close-order": assert opens==[2,4,5,6] and closes==[5,6,4,2] and moves==[(3,1,4)]
            else: assert moves==[(2,1,3)],(name,moves)
            if name=="at-capacity": assert rows[-1]["peak"]==64
            if name=="receiver-cancel": assert event("file-move",3)<event("cancel",1)<event("file-close",3)<event("cancelled",1)
            if name=="sender-budget": assert event("file-move",3)<event("resource",2)<event("file-close",3)
            if name=="sender-cancel": assert event("file-move",3)<event("cancel",2)<event("cancelled",2)<event("file-close",3)
            check={"value":want,"opened":opens,"closed":closes,"moves":moves,"trace":rows,"image_sha256":digest(image)}
            if probe:
                observed=proc(probe,"real","run",image,*args)
                audit=json.loads(observed.stderr)
                assert observed.stdout.strip()==want and audit["copy_attempts"]==audit["acquired"]==audit["closed"]==len(opens) and audit["remaining"]==0
                check["kernel"]=audit
            results[name]=check
        if probe:
            image=work/"example/image.obc"
            # The child succeeded; the receiving group's reserved issue slot
            # must retain the typed close failure.
            source=DEMO.read_text(encoding="utf8").split("\n4 함수 주함수")[0]+"\n"
            issues=result("option<list<task.issue>>","task.start_error")
            source+=fn(9,"main",SRC,issues,["const g value:propagate(task.scope(호출자(원본:src)))",
                       branches("task.wait(g)",("실패(e)",["return ok(task.issues(g))"]),("성공(v)",["return ok(task.issues(g))"]))])
            raw=work/"close-issue.omni";raw.write_text(source,encoding="utf8")
            issue=proc(probe,"close","run",raw,"--read-file",DATA)
            assert issue.stdout.strip()=="성공(있음([정리문제(3, 실행실패(파일닫기실패(Win32 31)))]))"
            observed=proc(probe,"close","trace-tasks",image,"--read-file",DATA)
            rows=[json.loads(s) for s in observed.stdout.splitlines()]
            kernel=json.loads(observed.stderr)
            assert rows[-1]["value"]=="성공(실패(작업중단(하위작업실패)))"
            order=[(r["event"],r["ticket"]) for r in rows[:-1]]
            wanted=[("file-move",3),("done",2),("file-close-failed",3),("child-failed",1)]
            assert [r for r in order if r in wanted]==wanted
            assert kernel["acquired"]==kernel["remaining"]==kernel["close_failures"]==1 and kernel["closed"]==0
            faults["receiver-close"]={"value":rows[-1]["value"],"issue":issue.stdout.strip(),"kernel":kernel,"trace":rows}
            failed=proc(probe,"read","run",image,"--read-file",DATA)
            assert failed.stdout.strip()=='성공(실패(실행실패("read_failed")))'
            k=json.loads(failed.stderr)
            assert k["acquired"]==k["closed"]==1 and k["remaining"]==0
            faults["receiver-read"]={"value":failed.stdout.strip(),"kernel":k}
        example=work/"example/package.ons"
        views=[]
        for language in ("ko","en","both"):
            for mode in ("explicit","compact"):
                raw=work/(language+"-"+mode+".omni")
                pkg=raw.with_suffix(".ons")
                proc(exe,"unpack",example,raw,"--lang",language,"--"+mode)
                proc(exe,"pack",pkg,raw)
                assert pkg.read_bytes()==example.read_bytes()
                views.append(raw.stem)
        for img,version in ((work/"example/image.obc",11),(ROOT/"output/seed-0.23-dev-files/첫바이트.obc",12)):
            data=bytearray(img.read_bytes()[:-64]);data[8]=version
            bad=work/"profile.obc";bad.write_bytes(data+hashlib.sha256(data).hexdigest().encode())
            proc(exe,"check",bad,error="E_OBC")
        assert proc(exe,"run",ROOT/"output/seed-0.23-dev-files/첫바이트.obc","--read-file",DATA).stdout.strip()==results["example"]["value"]
        src=work/"wrong.omni"
        src.write_text(fn(1,"main",[("r",READER)],result(READER),["return file.move_read(r,1)"]),encoding="utf8")
        proc(exe,"check",src,error="E_TYPE")
        proc(exe,"run",example,error="E_ENTRY")
    return {"executable_sha256":digest(exe),"cases":results,"views":views,"host_faults":faults,"passed":True}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path,default=ROOT/"build/omnis.exe",nargs="?")
    p.add_argument("--probe",type=Path)
    args=p.parse_args()
    data=run(args.exe.resolve(),args.probe.resolve() if args.probe else None)
    (ROOT/"build"/(args.exe.stem+"-handoff.json")).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(data["cases"]),"handoff programs,",len(data["views"]),"round trips")
