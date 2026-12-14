"""Exercise channel admission, ownership and cancellation through native Omnis entry points."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from source_fixture import fixed_id, pin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/tasks/한칸전달.omni"
NUM = "unsigned<8>"
ERROR = "channel.error"
RX, TX = [f"channel.{name}<{NUM}>" for name in ("receive_end","send_end")]


def call(exe, *args, error=None):
    result = subprocess.run([exe,*args],capture_output=True,timeout=40,env={**os.environ,"PATH":""})
    if error:
        assert result.returncode and error in result.stderr.decode(), (args,result.stdout,result.stderr.decode())
    else:
        assert result.returncode==0, (args,result.stderr.decode(),result.stdout.decode())
    return result.stdout


def fn(index, name, inputs, output, lines):
    nodes=[f"{index} function {name}"]
    declarations=[f"input {key} type:{kind}" for key,kind in inputs]+["output "+output]
    for line,s in enumerate(declarations+lines,1):
        path=f"{index}-{line}"
        nodes.append(path+" "+s.replace("@",path))
    return "\n".join(nodes)+"\n"


def match(value, failure, success, ok="v", err="e"):
    result=f"대조 값:{value}"
    for arm,pattern,body in ((1,f"실패({err})",failure),(2,f"성공({ok})",success)):
        result+=f"\n@-{arm} 경우 패턴:{pattern}"
        for k,stmt in enumerate(body,1):
            prefix=f"@-{arm}-{k}"
            result+="\n"+prefix+" "+stmt.replace("@",prefix)
    return result


def choose(condition, yes, no):
    return f"조건 값:({condition})\n@-1 참일때\n@-1-1 {yes}\n@-2 거짓일때\n@-2-1 {no}"


def prog(lines, item="boolean", mode="open", output="boolean"):
    return fn(1,"main",[],f"result<{output},{ERROR}>",[
        f"const rx value:propagate(channel.{mode}<{item}>())",
        "const tx value:channel.sender(rx)",*lines])


def check_trace(trace):
    """Independent state oracle. Every acceptance is consumed at most once."""
    cells={}
    for e in trace[:-1]:
        event=e["event"]
        if not event.startswith("channel-"):
            continue
        kind=event[8:]
        n=e["channel"]
        if kind in ("open","open-direct"):
            assert n not in cells
            cells[n]={"direct":kind=="open-direct","permit":False,"buffered":False,"closed":False,
                      "waiting":None,"handoff":False}
            continue
        cell=cells[n]
        if kind in ("wait-receive","permit"):
            assert not cell["closed"] and not cell["buffered"]
            if kind=="permit":
                assert not cell["direct"]
            else:
                cell["waiting"]=e["actor"]
            cell["permit"]=True
        elif kind=="wait-send":
            assert not cell["closed"] and (not cell["permit"] or cell["buffered"])
        elif kind=="accept":
            assert not cell["direct"] and cell["permit"] and not cell["buffered"] and not cell["closed"]
            cell.update(permit=False,buffered=True)
        elif kind=="handoff":
            assert cell["direct"] and not cell["closed"] and cell["waiting"] is not None
            cell.update(permit=False,handoff=True)
        elif kind=="read":
            if cell["direct"]:
                assert cell["handoff"] and cell["waiting"]==e["actor"]
            else:
                assert cell["buffered"]
            cell.update(buffered=False,handoff=False,waiting=None)
        elif kind=="close":
            assert not cell["closed"] and e["buffered"]==cell["buffered"]
            cell["closed"]=True
        elif kind=="recover":
            assert cell["closed"] and cell["buffered"] and not cell["direct"]
            cell["buffered"]=False
        else:
            raise AssertionError(e)
    assert not any(c["handoff"] for c in cells.values())
    if cells:
        assert trace[-1]["channelParks"]==sum(e["event"] in ("channel-wait-send","channel-wait-receive") for e in trace)


def cancelling(after_accept):
    # The receiver grants one permit, then stays busy. Admission of the first
    # send provides the synchronization; the schedule need not be guessed.
    receiver=fn(1,"receiver",[("rx",RX)],f"result<boolean,{ERROR}>",[
        "const permission value:propagate(channel.arm(rx))",
        "var k type:integer value:0","loop mode:times count:500\n@-1 set target:k value:k+1","return ok(true)"])
    sender=fn(2,"sender",[("tx",TX)],f"result<boolean,{ERROR}>",["return channel.send(tx,unsigned<8>.of(99))"])
    if after_accept:
        verify_empty=match("channel.recover(rx)",[choose('channel.error_code(e) = "empty"',
                          "return ok(integer.widen(first))","return ok(3)")],["return ok(4)"])
        recover=match("channel.recover(rx)",["return ok(2)"],[verify_empty],ok="first")
        body=["const worker value:propagate(task.start(receiver(rx:rx)))",
              match("channel.send(channel.sender(rx),unsigned<8>.of(37))",["return ok(1)"],
                    ["const cancelled value:task.cancel(worker)",recover],ok="ack")]
    else:
        body=["const worker value:propagate(task.start(sender(tx:channel.sender(rx))))",
              "var k type:integer value:0","loop mode:times count:20\n@-1 set target:k value:k+1",
              "const cancelled value:task.cancel(worker)",
              match("channel.receive(rx)",[choose('channel.error_code(e) = "peer_cancelled"',
                    "return ok(77)","return ok(2)")],["return ok(1)"])]
    controller=fn(3,"control",[("rx",RX)],"result<integer,task.start_error>",body)
    root=fn(4,"main",[],f"result<result<integer,task.start_error>,{ERROR}>",[
        "const rx value:propagate(channel.open<unsigned<8>>())","return ok(control(rx:rx))"])
    return receiver+sender+controller+root


def sender_exit(budget):
    after=["loop mode:times count:500\n@-1 const f value:0","return ok(true)"] if budget else ['return err("failed")']
    sender=fn(1,"worker",[("tx",TX)],"result<boolean,text>",[
        match("channel.send(tx,unsigned<8>.of(9))",['return err("send")'],after)])
    drain=fn(2,"drain",[("rx",RX)],"result<unsigned<8>,channel.error>",[
        "const first value:propagate(channel.receive(rx))","return channel.receive(rx)"])
    controller=fn(3,"drive",[("rx",RX)],"result<result<unsigned<8>,channel.error>,task.start_error>",[
        "const w value:propagate(task.start(worker(tx:channel.sender(rx))"+(",100" if budget else "")+"))",
        "return ok(drain(rx:rx))"])
    root=fn(4,"main",[],"result<result<result<unsigned<8>,channel.error>,task.start_error>,channel.error>",[
        "const rx value:propagate(channel.open<unsigned<8>>())","return ok(drive(rx:rx))"])
    return sender+drain+controller+root


def competing_receiver():
    reader=fn(1,"intruder",[("rx",RX)],"result<text,text>",[
        match("channel.receive(rx)",["return ok(channel.error_code(e))"],['return ok("unexpected")'])])
    controller=fn(2,"drive",[("rx",RX)],"result<result<text,task_reason<text>>,task.start_error>",[
        "const w value:propagate(task.start(intruder(rx:rx)))","return ok(task.wait(w))"])
    root=fn(3,"main",[],"result<result<result<text,task_reason<text>>,task.start_error>,channel.error>",[
        "const rx value:propagate(channel.open<unsigned<8>>())","const permit0 value:propagate(channel.arm(rx))",
        "return ok(drive(rx:rx))"])
    return reader+controller+root


def cancel_after_direct():
    reader=fn(1,"reader",[("rx",RX)],"result<boolean,channel.error>",[
        "const got value:propagate(channel.receive(rx))",
        "loop mode:times count:500\n@-1 const f value:0","return ok(true)"])
    cancelled=[ "const stopped value:task.cancel(w)",
                match("channel.recover(rx)",["return ok(channel.error_code(e))"],['return ok("duplicate")']) ]
    drive=fn(2,"drive",[("rx",RX)],"result<text,task.start_error>",[
        "const w value:propagate(task.start(reader(rx:rx)))",
        match("channel.send(channel.sender(rx),unsigned<8>.of(37))",['return ok("send failed")'],cancelled,ok="ack")])
    root=fn(3,"main",[],"result<result<text,task.start_error>,channel.error>",[
        "const rx value:propagate(channel.direct<unsigned<8>>())","return ok(drive(rx:rx))"])
    return reader+drive+root


def stream(n, direct):
    sender=fn(1,"worker",[("tx",TX)],"result<boolean,channel.error>",[
        "var x type:integer value:0",f"loop mode:times count:{n}\n@-1 const ack value:propagate(channel.send(tx,unsigned<8>.wrap(x)))\n@-2 set target:x value:x+1",
        "return ok(true)"])
    consumer=fn(2,"consume",[("rx",RX)],"result<integer,channel.error>",[
        "var total type:integer value:0",f"loop mode:times count:{n}\n@-1 const x value:propagate(channel.receive(rx))\n@-2 set target:total value:total*256+integer.widen(x)",
        "return ok(total)"])
    drive=fn(3,"drive",[("rx",RX)],"result<result<integer,channel.error>,task.start_error>",[
        "const w value:propagate(task.start(worker(tx:channel.sender(rx))))","return ok(consume(rx:rx))"])
    root=fn(4,"main",[],"result<result<result<integer,channel.error>,task.start_error>,channel.error>",[
        "const rx value:propagate(channel."+("direct" if direct else "open")+"<unsigned<8>>())","return ok(drive(rx:rx))"])
    return sender+consumer+drive+root


def programs():
    ex=EXAMPLE.read_text(encoding="utf8")
    permit="const permission value:propagate(channel.arm(rx))"
    accepted="const accepted value:propagate(channel.send(tx,false))"
    boxed=("1 record Box\n1-1 field keep type:channel.receive_end<boolean>\n"
           +fn(2,"makebox",[],"result<Box,channel.error>",[
               "const rx value:propagate(channel.open<boolean>())",permit,
               "const ack value:propagate(channel.send(channel.sender(rx),true))",
               "return ok(Box(keep:rx))"])
           +fn(3,"main",[],"result<boolean,channel.error>",[
               "const box0 value:propagate(makebox())",
               "loop mode:times count:30\n@-1 const filler value:0",
               "return channel.receive(box0.keep)"]))
    return {
        "record-keeps-endpoint":(boxed,"성공(참)"),
        "dinner":(ex,"성공(7)"),
        "direct":(ex.replace("연결.열기<","연결.직접열기<"),"성공(7)"),
        "stream-buffered":(stream(32,False),f"성공(성공(성공({int.from_bytes(bytes(range(32)),'big')})))"),
        "stream-direct":(stream(32,True),f"성공(성공(성공({int.from_bytes(bytes(range(32)),'big')})))"),
        "peer-failed":(sender_exit(False),"성공(성공(실패(peer_failed)))"),
        "peer-limited":(sender_exit(True),"성공(성공(실패(peer_limited)))"),
        "other-receiver":(competing_receiver(),'성공(성공(성공("wrong_owner")))'),
        "direct-committed-cancel":(cancel_after_direct(),'성공(성공("empty"))'),
        "buffered-cancel":(cancelling(True),"성공(성공(37))"),
        "parked-cancel":(cancelling(False),"성공(성공(77))"),
        "direct-parked-cancel":(cancelling(False).replace("channel.open<","channel.direct<"),"성공(성공(77))"),
        "slot-full":(prog([permit,accepted,"return channel.arm(rx)"]),"실패(slot_full)"),
        "recover-open":(prog([permit,accepted,"return channel.recover(rx)"]),"실패(still_open)"),
        "direct-permit":(prog(["return channel.arm(rx)"],mode="direct"),"실패(direct_requires_receive)"),
        "drain-after-close":(prog([permit,accepted,"const closed0 value:propagate(channel.close(tx))","return channel.receive(rx)"]),"성공(거짓)"),
        "closed-empty":(prog(["const closed0 value:propagate(channel.close(tx))","return channel.receive(rx)"]),"실패(closed)"),
        "unknown":(prog([permit,"const sent value:propagate(channel.send(tx,logic.unknown_value))","return channel.receive(rx)"],item="logic",output="logic"),"성공(모름)"),
        "wide":(prog([permit,"const sent value:propagate(channel.send(tx,unsigned<64>.of(18446744073709551615)))","return channel.receive(rx)"],
                     item="unsigned<64>",output="unsigned<64>"),"성공(18446744073709551615)"),
        "many":(fn(1,"main",[],"result<integer,channel.error>",[
            "var total type:integer value:0",
            "loop mode:times count:120\n@-1 const rx value:propagate(channel.open<boolean>())\n@-2 const tx value:channel.sender(rx)\n@-3 const ready value:propagate(channel.arm(rx))\n@-4 const sent value:propagate(channel.send(tx,true))\n@-5 const got value:propagate(channel.receive(rx))\n@-6 const closed0 value:propagate(channel.close(rx))\n@-7 set target:total value:total+1",
            "return ok(total)"]),"성공(120)")}


def verify(exe, folder, export):
    report={"runtime":hashlib.sha256(exe.read_bytes()).hexdigest(),"cases":{}}
    for name,(src,expected) in programs().items():
        case=folder/name
        case.mkdir()
        source,package,image=[case/("case."+ext) for ext in ("omni","ons","obc")]
        source.write_text(pin(src,"channels/"+name,0,True),encoding="utf8")
        call(exe,"pack",package,source)
        call(exe,"build",package,image)
        assert image.read_bytes()[8]==13
        reference=None
        for file in (source,package,image):
            call(exe,"check",file)
            assert call(exe,"run",file).decode().strip()==expected
            trace=list(map(json.loads,call(exe,"trace-tasks",file).splitlines()))
            assert trace[-1]["value"]==expected
            check_trace(trace)
            if reference is None:
                reference=trace
            assert trace==reference
        assert call(exe,"run-ir",source).decode().strip()==expected
        counts=Counter(e["event"] for e in trace)
        if name=="buffered-cancel":
            assert counts["channel-accept"]==counts["channel-recover"]==1 and not counts["channel-read"]
            assert any(e.get("reason")=="peer_cancelled" and e["buffered"] for e in trace)
        if name.endswith("parked-cancel"):
            assert counts["channel-wait-send"]==1 and not counts["channel-accept"] and not counts["channel-handoff"]
        if name=="direct":
            assert counts["channel-handoff"]==2 and not counts["channel-accept"]
        if name=="direct-committed-cancel":
            events=[r["event"] for r in trace]
            assert events.index("channel-handoff")<events.index("channel-read")<events.index("cancel")<events.index("cancelled")
            assert not counts["channel-recover"]
        if name=="dinner":
            assert counts["channel-wait-send"] and counts["channel-accept"]==2
            for lang in ("ko","en","both"):
                view=case/(lang+".omni")
                call(exe,"unpack",package,view,"--lang",lang,"--compact")
                assert call(exe,"run",view).decode().strip()==expected
                repacked=case/(lang+".ons")
                call(exe,"pack",repacked,view)
                assert repacked.read_bytes()==package.read_bytes()
            entry_name="주함수"
            rev=list(map(json.loads,call(exe,"run-revisions",entry_name,package,package).splitlines()))
            assert rev[1]["reused"]>0 and rev[0]["value"]==rev[1]["value"]==expected
            effects=json.loads(call(exe,"effects",package,fixed_id("channels/dinner/0/3")))
            assert "channel.send" in str(effects) and "channel.receive" in str(effects)
            if export:
                (export/"한칸전달.ons").write_bytes(package.read_bytes())
                (export/"한칸전달.obc").write_bytes(image.read_bytes())
        if export and name in ("dinner","direct","buffered-cancel","parked-cancel","direct-committed-cancel"):
            (export/(name+".jsonl")).write_bytes(call(exe,"trace-tasks",image))
        report["cases"][name]={"value":expected,"counts":dict(counts),"bytecodeBytes":image.stat().st_size}
    return report


def boundaries(exe, folder):
    path=folder/"boundary.omni"
    for code,error in [
        (prog(["return channel.send(rx,true)"]),"E_CHANNEL_TYPE"),
        (prog(["return channel.receive(tx)"]),"E_CHANNEL_TYPE"),
        (prog(["return channel.send(tx,3)"]),"E_CHANNEL_TYPE"),
        (prog(["return ok(true)"],item="integer"),"E_CHANNEL_TYPE"),
        (prog(["const forgotten value:channel.send(tx,true)","return ok(true)"]),"E_UNHANDLED"),
        (prog(["return channel.send(tx,true)"]),"E_TASK_CYCLE")]:
        path.write_text(code,encoding="utf8")
        call(exe,"run",path,error=error)
    # Old programs may call their record 'channel' and one of its fields 'send'.
    path.write_text("1 record R\n1-1 field send type:boolean\n2 function main\n2-1 output boolean\n2-2 const channel value:R(send:true)\n2-3 return channel.send\n",encoding="utf8")
    assert call(exe,"run",path).decode().strip()=="참"
    path.write_text(fn(1,"main",[],"result<channel.receive_end<boolean>,channel.error>",["return channel.open<boolean>()"]),encoding="utf8")
    probe=ROOT/"build/omnis-file-probe.exe"
    assert call(probe,"channel-space","run",path).decode().strip()=="실패(no_space)"
    prior=ROOT/"output/wait-sites-0.23"
    old=folder/"previous.exe"
    with zipfile.ZipFile(prior/"trial-runtime.zip") as z:
        old.write_bytes(z.read("build/omnis.exe"))
    assert hashlib.sha256(old.read_bytes()).hexdigest()==json.loads((prior/"manifest.json").read_bytes())["executable"]
    base=prior/"저녁준비.ons"
    for name,compiler in (("old",old),("current",exe)):
        call(compiler,"build",base,folder/(name+".obc"))
    assert (folder/"old.obc").read_bytes()==(folder/"current.obc").read_bytes()
    assert call(old,"trace-tasks",folder/"current.obc")==call(exe,"trace-tasks",folder/"old.obc")
    call(old,"check",folder/"dinner/case.obc",error="E_OBC")
    # An imported receiver operation and its caller share the authenticated
    # endpoint type across a real package boundary.
    lib=folder/"reader.ons"
    path.write_text(fn(1,"takevalue module:M visibility:public",[("rx","channel.receive_end<boolean>")],
                       "result<boolean,channel.error>",["return channel.receive(rx)"]),encoding="utf8")
    call(exe,"pack",lib,path)
    lock,image=folder/"test.lock",folder/"linked.obc"
    call(exe,"lock",lock,lib,"M","A")
    path.write_text(prog(["const permission value:propagate(channel.arm(rx))",
                         "const ack value:propagate(channel.send(tx,true))","return A::takevalue(rx:rx)"]),encoding="utf8")
    call(exe,"link",image,lock,path,lib)
    assert call(exe,"run",image).decode().strip()=="성공(참)"
    call(exe,"verify-link",image,lock,path,lib)
    wrong_version=bytearray(image.read_bytes()[:-64])
    wrong_version[8]=12
    broken=folder/"feature-mismatch.obc"
    broken.write_bytes(wrong_version+hashlib.sha256(wrong_version).hexdigest().encode())
    call(exe,"check",broken,error="E_OBC")


def transitions(exe, folder):
    """Five reachable buffered states by five API actions, one isolated actor."""
    actions=("arm","send","receive","close","recover")
    table={"idle":       ("ok","blocked","blocked","ok","still_open"),
           "permitted":  ("ok","ok","blocked","ok","still_open"),
           "full":       ("slot_full","blocked","value","ok","still_open"),
           "closed":     ("closed","closed","closed","again","empty"),
           "closed-full":("closed","closed","value","again","value")}
    arm="const permitted value:propagate(channel.arm(rx))"
    send="const sent value:propagate(channel.send(tx,false))"
    close="const ended value:propagate(channel.close(tx))"
    states={"idle":[],"permitted":[arm],"full":[arm,send],"closed":[close],"closed-full":[arm,send,close]}
    expressions=("channel.arm(rx)","channel.send(tx,true)","channel.receive(rx)","channel.close(rx)","channel.recover(rx)")
    path=folder/"transitions.omni"
    for state,setup in states.items():
        for op,expr,want in zip(actions,expressions,table[state],strict=True):
            path.write_text(prog([*setup,"return "+expr]),encoding="utf8")
            if want=="blocked":
                call(exe,"run",path,error="E_TASK_CYCLE")
            else:
                trace=list(map(json.loads,call(exe,"trace-tasks",path).splitlines()))
                check_trace(trace)
                expected={"ok":"성공(참)","again":"성공(거짓)","value":"성공(거짓)"}.get(want,"실패("+want+")")
                assert trace[-1]["value"]==expected,(state,op,trace)
    return {state:dict(zip(actions,expected,strict=True)) for state,expected in table.items()}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        report=verify(args.exe.resolve(),Path(tmp),args.out)
        boundaries(args.exe.resolve(),Path(tmp))
        report["bufferTransitions"]=transitions(args.exe.resolve(),Path(tmp))
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(len(report["cases"]),"channel programs x 3 formats; admission failure, rejection and backward compatibility checked.")
