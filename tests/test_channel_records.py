"""Check bounded record transfers and aggregate slot admission through the real CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from source_fixture import pin
from test_channels import ROOT, call, check_trace, choose, fn, match

EXAMPLE = ROOT/"examples/tasks/게임입력전달.omni"
EXPECTED = "성공(입력표본(위치: 좌표(가로: -12, 세로: 34), 누름: 모름, 압력: 없음))"
DECL = "1 record Packet\n1-1 field byte0 type:unsigned<8>\n1-2 field spare type:option<unsigned<8>>\n"
OPEN = "const rx value:propagate(channel.open<Packet>())"
READY = "const ready value:propagate(channel.arm(rx))"
SEND = "const sent value:propagate(channel.send(channel.sender(rx),sample))"
CLOSE = "const closed0 value:propagate(channel.close(rx))"
AGAIN = "return channel.open<Packet>()"
END = "result<channel.receive_end<Packet>,channel.error>"
SAMPLE = "const sample value:Packet(byte0:37,spare:some(unsigned<8>.of(0)))"


def record_program(body, output=END):
    return DECL+fn(2,"main",[],output,body)


def outputs(exe, folder, name, source):
    paths = [folder/(name+"."+ext) for ext in ("omni","ons","obc")]
    paths[0].write_text(pin(source,"record-channel/"+name,0,True),encoding="utf8")
    call(exe,"pack",paths[1],paths[0])
    call(exe,"build",paths[1],paths[2])
    assert paths[2].read_bytes()[8]==14
    return paths


def forms(exe, paths, limit, expected):
    for path in paths:
        call(exe,"check",path)
        args=[path,"--channel-bytes",str(limit)]
        assert call(exe,"run",*args).decode().strip()==expected,(path,limit,expected)
        trace=list(map(json.loads,call(exe,"trace-tasks",*args).splitlines()))
        assert trace[-1]["value"]==expected
        check_trace(trace)
    return trace


def probe(path):
    proc=subprocess.run([ROOT/"build/omnis-file-probe.exe","channel-deny-after-open","run",path],
                        capture_output=True,check=True,timeout=25)
    sizes=json.loads(proc.stderr.splitlines()[0])
    return proc.stdout.decode().strip(),sizes


def verify(exe, work, out):
    sample=EXAMPLE.read_text(encoding="utf8")
    path=work/"trial.omni"
    path.write_text(record_program([SAMPLE,OPEN,READY,SEND,CLOSE,"return channel.recover(rx)"],
                                  "result<Packet,channel.error>"),encoding="utf8")
    value,info=probe(path)
    assert value=="성공(Packet(byte0: 37, spare: 있음(0)))" and info["deniedAfterOpen"]==0
    path.write_text(record_program([OPEN,AGAIN]),encoding="utf8")
    refusal,control=probe(path)
    assert refusal=="실패(no_space)" and control["deniedAfterOpen"]==1
    v,h,s=(info[k] for k in ("valueBytes","blockHeader","storageHeader"))
    # Root descriptor + two record blocks (2+3 fields) + one possible boxed option payload.
    game_size=7*v+3*h+2*s
    packet_size=4*v+2*h+s
    checks={}
    game=outputs(exe,work,"game",sample)
    for name,n,expected in [("exact",game_size,EXPECTED),("short",game_size-1,'실패("no_space")')]:
        trace=forms(exe,game,n,expected)
        opens=[row for row in trace if row["event"]=="channel-open"]
        assert [r["reservedSlotBytes"] for r in opens]==([game_size] if name=="exact" else [])
        refused=[r for r in trace if r["event"]=="slot-refused"]
        assert refused==([] if name=="exact" else [{"event":"slot-refused","actor":0,"slotLimitBytes":n,
                                                    "accountedSlotBytes":0,"requiredSlotBytes":game_size}])
        checks[name]={"budget":n,"result":expected,"published":len(opens)}
        if out:
            (out/(name+".jsonl")).write_bytes(call(exe,"trace-tasks",game[2],"--channel-bytes",str(n)))
    direct=outputs(exe,work,"direct",sample.replace("연결.열기<","연결.직접열기<"))
    trace=forms(exe,direct,0,EXPECTED)
    assert next(row for row in trace if row["event"]=="channel-open-direct")["reservedSlotBytes"]==0
    assert sum(row["event"]=="channel-handoff" for row in trace)==1
    checks["direct"]={"budget":0,"result":EXPECTED}
    assert call(exe,"run-ir",game[0],"--channel-bytes",str(game_size)).decode().strip()==EXPECTED
    saved=work/"game-trace.jsonl"
    saved.write_bytes(call(exe,"trace-tasks",game[2]))
    answer=json.loads(call(sys.executable,"-X","utf8",ROOT/"experiments/ai_view/channel_view.py",saved,"--channel","1"))
    assert answer["reservedSlotBytes"]==game_size and answer["accepted"]==answer["read"]==1
    for lang in ("ko","en","both"):
        view=work/(lang+".omni")
        call(exe,"unpack",game[1],view,"--lang",lang,"--compact")
        repacked=work/(lang+".ons")
        call(exe,"pack",repacked,view)
        assert repacked.read_bytes()==game[1].read_bytes()

    cases={
        "two-fit":([OPEN,AGAIN],2*packet_size,"성공(수신끝)"),
        "two-exceed":([OPEN,AGAIN],2*packet_size-1,"실패(no_space)"),
        "closed-releases":([OPEN,CLOSE,AGAIN],packet_size,"성공(수신끝)"),
        "closed-full-holds":([SAMPLE,OPEN,READY,SEND,CLOSE,AGAIN],packet_size,"실패(no_space)"),
        "recovered-releases":([SAMPLE,OPEN,READY,SEND,CLOSE,"const got value:propagate(channel.recover(rx))",AGAIN],
                              packet_size,"성공(수신끝)"),
        "read-closed-releases":([SAMPLE,OPEN,READY,SEND,CLOSE,"const got value:propagate(channel.receive(rx))",AGAIN],
                                packet_size,"성공(수신끝)"),
        "read-open-holds":([SAMPLE,OPEN,READY,SEND,"const got value:propagate(channel.receive(rx))",AGAIN],
                           packet_size,"실패(no_space)"),
        "mixed-slot-budget":([OPEN,"const other0 value:propagate(channel.open<boolean>())",CLOSE,AGAIN],
                             packet_size+v,"성공(수신끝)"),
        "mixed-too-small":([OPEN,"const other0 value:propagate(channel.open<boolean>())",AGAIN],
                           packet_size+v-1,"실패(no_space)"),
    }
    for name,(body,limit,expected) in cases.items():
        trace=forms(exe,outputs(exe,work,name,record_program(body)),limit,expected)
        checks[name]={"budget":limit,"result":trace[-1]["value"]}
        if name=="closed-full-holds":
            assert next(r for r in trace if r["event"]=="slot-refused")["accountedSlotBytes"]==packet_size

    # Discard complete temporary frames. Admission recovers even with spare heap
    # and the regular collector's normal cycle far away. A live rx still binds its budget.
    worker=fn(2,"once",[],"result<boolean,channel.error>",[OPEN,READY,"return ok(true)"])
    loop=fn(3,"main",[],"result<boolean,channel.error>",[
        "loop mode:times count:150\n@-1 const step0 value:propagate(once())","return ok(true)"])
    traces=forms(exe,outputs(exe,work,"discard",DECL+worker+loop),packet_size,"성공(참)")
    assert sum(r["event"]=="channel-open" for r in traces)==150
    checks["discard"]={"budget":packet_size,"opens":150}
    inline=record_program(["loop mode:times count:150\n@-1 "+OPEN+"\n@-2 "+READY,"return ok(true)"],
                          "result<boolean,channel.error>")
    trace=forms(exe,outputs(exe,work,"inline-discard",inline),packet_size,"성공(참)")
    assert sum(r["event"]=="channel-open" for r in trace)==150
    checks["inline-discard"]={"budget":packet_size,"opens":150}
    outer=record_program([OPEN,"loop mode:times count:2\n@-1 const ready0 value:propagate(channel.arm(rx))",AGAIN])
    forms(exe,outputs(exe,work,"outer-live",outer),packet_size,"실패(no_space)")
    checks["outer-live"]="실패(no_space)"
    # One endpoint escapes the loop into a preexisting outer variable.
    escaped=record_program(["var kept type:option<channel.receive_end<Packet>> value:none",
        "loop mode:times count:1\n@-1 "+OPEN+"\n@-2 set target:kept value:some(rx)",AGAIN])
    forms(exe,outputs(exe,work,"escaped",escaped),packet_size,"실패(no_space)")
    checks["escaped"]="실패(no_space)"

    # Keep the first immutable record after the same slot is reused.
    body=[SAMPLE,OPEN,READY,SEND,"const first value:propagate(channel.receive(rx))",
          "const ready2 value:propagate(channel.arm(rx))",
          "const second value:record.copy(sample,byte0:unsigned<8>.of(91))",
          "const sent2 value:propagate(channel.send(channel.sender(rx),second))",
          "const next0 value:propagate(channel.receive(rx))",
          "return ok(integer.widen(first.byte0)*100+integer.widen(next0.byte0))"]
    trace=forms(exe,outputs(exe,work,"immutable",record_program(body,"result<integer,channel.error>")),packet_size,"성공(3791)")
    checks["immutable"]=trace[-1]["value"]

    # Cancel an actual bound consumer after it granted one buffered deposit.
    rx="channel.receive_end<Packet>"
    worker=fn(2,"worker",[("rx",rx)],"result<boolean,channel.error>",[
        READY,"loop mode:times count:500\n@-1 const spin value:0","return ok(true)"])
    finish=fn(3,"finish",[("rx",rx)],"result<Packet,channel.error>",[
        match("channel.open<Packet>()",
              [choose('channel.error_code(e) = "no_space"',
                      'const got value:propagate(channel.recover(rx))\n@-1-2 const fresh value:propagate(channel.open<Packet>())\n@-1-3 return ok(got)',
                      'return err(e)')],
              ['return channel.receive(rx)'])])
    drive=fn(4,"drive",[("rx",rx)],"result<result<Packet,channel.error>,task.start_error>",[
        "const task0 value:propagate(task.start(worker(rx:rx)))",SAMPLE,
        match("channel.send(channel.sender(rx),sample)",["return ok(err(e))"],
              ["const stopped value:task.cancel(task0)","return ok(finish(rx:rx))"],ok="ack")])
    main=fn(5,"main",[],"result<result<result<Packet,channel.error>,task.start_error>,channel.error>",[OPEN,"return ok(drive(rx:rx))"])
    trace=forms(exe,outputs(exe,work,"cancel",DECL+worker+finish+drive+main),packet_size,"성공(성공(성공(Packet(byte0: 37, spare: 있음(0)))))")
    assert sum(r["event"]=="channel-recover" for r in trace)==1 and sum(r["event"]=="channel-open" for r in trace)==2
    checks["cancel"]=trace[-1]["value"]

    if out:
        for p in game[1:]:
            (out/("게임입력전달"+p.suffix)).write_bytes(p.read_bytes())
    return {"runtime":hashlib.sha256(exe.read_bytes()).hexdigest(),"sizes":info,"gameSlotBytes":game_size,
            "packetSlotBytes":packet_size,"postOpenAllocationControl":control,"cases":checks}


def boundaries(exe, work, scalar_bytes):
    path=work/"rejected.omni"
    unavailable=["text","integer","rational","list<boolean>","channel.receive_end<boolean>","file.reader",
                 "task<boolean,text>","result<boolean,text>","option<Packet>"]
    for kind in unavailable:
        declarations=f"1 record Packet\n1-1 field x type:{kind}\n"
        for source in (declarations+fn(2,"main",[],END,[AGAIN]),
                       declarations+fn(2,"main",[("unused","channel.send_end<Packet>")],"boolean",["return true"])):
            path.write_text(source,encoding="utf8")
            call(exe,"check",path,error="E_CHANNEL_TYPE")
    # Equal-shaped record declarations are separate nominal types.
    path.write_text(DECL+"2 record Other\n2-1 field byte0 type:unsigned<8>\n2-2 field spare type:option<unsigned<8>>\n"
                    +fn(3,"main",[],"result<boolean,channel.error>",[OPEN,READY,
                        "return channel.send(channel.sender(rx),Other(byte0:2))"]),encoding="utf8")
    call(exe,"check",path,error="E_CHANNEL_TYPE")
    for bad in ("-1","2x","134217729","18446744073709551616"):
        call(exe,"run",EXAMPLE,"--channel-bytes",bad,error="E_CHANNEL_BUDGET")
    # A finite schema can have a conservative bound beyond this VM's memory.
    declarations="1 record L0\n1-1 field a type:boolean\n"
    for i in range(1,34):
        declarations+=f"{i+1} record L{i}\n{i+1}-1 field left type:L{i-1}\n{i+1}-2 field right type:L{i-1}\n"
    for mode,expected in (("open","실패(no_space)"),("direct","성공(수신끝)")):
        path.write_text(declarations+fn(35,"main",[],"result<channel.receive_end<L33>,channel.error>",
                                        [f"return channel.{mode}<L33>()"]),encoding="utf8")
        assert call(exe,"run",path).decode().strip()==expected
    archive=ROOT/"output/channels-0.23"
    old=work/"previous.exe"
    with zipfile.ZipFile(archive/"trial-runtime.zip") as z:
        old.write_bytes(z.read("build/omnis.exe"))
    assert hashlib.sha256(old.read_bytes()).hexdigest()==json.loads((archive/"manifest.json").read_bytes())["executable"]
    call(old,"check",work/"game.obc",error="E_OBC")
    payload=bytearray((work/"game.obc").read_bytes()[:-64]); payload[8]=13
    bad_image=work/"wrong-feature.obc"
    bad_image.write_bytes(payload+hashlib.sha256(payload).hexdigest().encode())
    call(exe,"check",bad_image,error="E_OBC")
    old_image=archive/"한칸전달.obc"
    renewed=work/"legacy.obc"
    # The bytecode includes the basename at build time; restore the fixture's original name.
    previous_source=work/"case.ons"
    previous_source.write_bytes((archive/"한칸전달.ons").read_bytes())
    call(exe,"build",previous_source,renewed)
    assert old_image.read_bytes()==renewed.read_bytes()
    assert call(old,"trace-tasks",old_image)==call(exe,"trace-tasks",renewed)
    # The same loop-root correction applies when executing an existing profile 13 image.
    path.write_text(fn(1,"main",[],"result<boolean,channel.error>",[
        "loop mode:times count:150\n@-1 const rx value:propagate(channel.open<boolean>())"
        "\n@-2 const r value:propagate(channel.arm(rx))","return ok(true)"]),encoding="utf8")
    old_loop=work/"legacy-loop.obc"
    call(old,"build",path,old_loop)
    for artifact in (path,old_loop):
        assert call(exe,"run",artifact,"--channel-bytes",str(scalar_bytes)).decode().strip()=="성공(참)"
    return len(unavailable)


def integrations(exe,work):
    src=work/"module.omni"
    lib,lock,image=[work/n for n in ("module.ons","module.lock","module.obc")]
    src.write_text(DECL.replace("1 record Packet","1 record Packet module:M visibility:public")+
        fn(2,"fetch module:M visibility:public",[("rx","channel.receive_end<Packet>")],
           "result<Packet,channel.error>",["return channel.receive(rx)"]),encoding="utf8")
    call(exe,"pack",lib,src)
    call(exe,"lock",lock,lib,"M","External")
    entry=work/"use.omni"
    entry.write_text(fn(1,"main",[],"result<integer,channel.error>",[
        OPEN.replace("<Packet>","<External::Packet>"),READY,
        "const ack value:propagate(channel.send(channel.sender(rx),External::Packet(byte0:205)))",
        "const got value:propagate(External::fetch(rx:rx))","return ok(integer.widen(got.byte0))"]),encoding="utf8")
    call(exe,"link",image,lock,entry,lib)
    call(exe,"verify-link",image,lock,entry,lib)
    assert call(exe,"run",image).decode().strip()=="성공(205)"

    # The endpoint and its optional child both refer to later declarations.
    # Sending a present child checks the boxed path through forced collections.
    forward=(fn(1,"main",[],"result<Packet,channel.error>",[
        OPEN,READY,"const sample value:Packet(child:some(Leaf(flag:false)))",SEND,CLOSE,
        "return channel.recover(rx)"])
        +"2 record Packet\n2-1 field child type:option<Leaf>\n3 record Leaf\n3-1 field flag type:boolean\n")
    forms(exe,outputs(exe,work,"forward",forward),134217728,"성공(Packet(child: 있음(Leaf(flag: 거짓))))")

    package=work/"game.ons"
    doc=json.loads(package.read_bytes())
    nominal=next(n for n in doc["nodes"] if n["attributes"].get("name")=="입력표본")
    renamed=work/"renamed.ons"
    call(exe,"rename",package,nominal["id"],"조작표본",renamed)
    changed=json.loads(renamed.read_bytes())
    assert [n["id"] for n in doc["nodes"]]==[n["id"] for n in changed["nodes"]]
    assert call(exe,"run",renamed).decode().strip()==EXPECTED.replace("입력표본","조작표본")
    impact=json.loads(call(exe,"impact",package,nominal["id"]))
    assert len(impact["affectedRoots"])>=3
    revisions=list(map(json.loads,call(exe,"run-revisions","주함수",package,package,renamed).splitlines()))
    assert revisions[1]["reused"]>0 and [r["value"] for r in revisions]==[EXPECTED,EXPECTED,EXPECTED.replace("입력표본","조작표본")]
    file_example=ROOT/"examples/files/첫바이트.omni"
    grant=ROOT/"examples/files/인사.txt"
    normal=call(exe,"run",file_example,"--read-file",grant)
    for args in (["--channel-bytes","0","--read-file",grant],["--read-file",grant,"--channel-bytes","0"]):
        assert call(exe,"run",file_example,*args)==normal
    return {"linkedValue":"성공(205)","forwardOptionalRecord":True,"stableIds":len(doc["nodes"]),"impactRoots":len(impact["affectedRoots"]),
            "reusedFunctions":revisions[1]["reused"]}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        exe=args.exe.resolve()
        report=verify(exe,Path(temp),args.out)
        report["rejectedFieldTypes"]=boundaries(exe,Path(temp),report["sizes"]["valueBytes"])
        report["integrations"]=integrations(exe,Path(temp))
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("Verified",len(report["cases"]),"transfer and reservation cases in source, package and bytecode.")
