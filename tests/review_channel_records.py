"""Compare paired-coordinate streams on two native editions, including the scalar control."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import tempfile
import time
import zipfile

from source_fixture import pin
from test_channels import ROOT,call,fn,check_trace


def stream(n,record):
    word="unsigned<16>"
    item="Point" if record else word
    decl="1 record Point\n1-1 field x type:unsigned<16>\n1-2 field y type:unsigned<16>\n" if record else ""
    emit="loop mode:times count:"+str(n)+"\n@-1 const x value:unsigned<16>.wrap(i)\n@-2 const y value:unsigned<16>.wrap(i+1)"
    if record:
        emit+="\n@-3 const sent value:propagate(channel.send(tx,Point(x:x,y:y)))"
    else:
        emit+="\n@-3 const sx value:propagate(channel.send(tx,x))\n@-4 const sy value:propagate(channel.send(tx,y))"
    emit+="\n@-5 set target:i value:i+1"
    sender=fn(2,"sender",[("tx",f"channel.send_end<{item}>")],"result<boolean,channel.error>",
              ["var i type:integer value:0",emit,"return ok(true)"])
    read=f"loop mode:times count:{n}"
    if record:
        read+="\n@-1 const p value:propagate(channel.receive(rx))"
        x,y="p.x","p.y"
    else:
        read+="\n@-1 const x value:propagate(channel.receive(rx))\n@-2 const y value:propagate(channel.receive(rx))"
        x,y="x","y"
    read+=f"\n@-3 set target:checksum value:(checksum*31+integer.widen({x})*257+integer.widen({y}))%65521"
    reader=fn(3,"reader",[("rx",f"channel.receive_end<{item}>")],"result<integer,channel.error>",
              ["var checksum type:integer value:0",read,"return ok(checksum)"])
    drive=fn(4,"drive",[("rx",f"channel.receive_end<{item}>")],"result<result<integer,channel.error>,task.start_error>",
             ["const worker value:propagate(task.start(sender(tx:channel.sender(rx))))","return ok(reader(rx:rx))"])
    main=fn(5,"main",[],"result<result<result<integer,channel.error>,task.start_error>,channel.error>",
            [f"const rx value:propagate(channel.open<{item}>())","return ok(drive(rx:rx))"])
    return decl+sender+reader+drive+main


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,required=True)
    out=cli.parse_args().out
    prior=ROOT/"output/channels-0.23"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        old=work/"previous.exe"
        with zipfile.ZipFile(prior/"trial-runtime.zip") as z:
            old.write_bytes(z.read("build/omnis.exe"))
        exe=ROOT/"build/omnis.exe"
        old_hash=hashlib.sha256(old.read_bytes()).hexdigest()
        assert old_hash==json.loads((prior/"manifest.json").read_bytes())["executable"]
        report={"previous":old_hash,"current":hashlib.sha256(exe.read_bytes()).hexdigest(),
                "metric":"Windows wall time for a fresh CLI process loading, checking and running .obc; 7 repetitions after warmup",
                "cases":{}}
        for n in (1,16,96):
            checksum=0
            for i in range(n):
                checksum=(checksum*31+i*257+i+1)%65521
            wanted=f"성공(성공(성공({checksum})))"
            paths={}
            data={}
            for mode,compiler,is_record in [("previous-scalar",old,False),("current-scalar",exe,False),("current-record",exe,True)]:
                text=stream(n,is_record)
                case=work/str(n)/mode
                case.mkdir(parents=True)
                source,package,image=[case/("main"+ext) for ext in (".omni",".ons",".obc")]
                source.write_text(pin(text,"paired-stream",0,True),encoding="utf8")
                call(compiler,"pack",package,source)
                call(compiler,"build",package,image)
                trace=list(map(json.loads,call(compiler,"trace-tasks",image).splitlines()))
                check_trace(trace)
                assert trace[-1]["value"]==wanted and call(compiler,"run",image).decode().strip()==wanted
                accepts=sum(e["event"]=="channel-accept" for e in trace)
                reads=sum(e["event"]=="channel-read" for e in trace)
                assert reads==accepts==(n if is_record else 2*n)
                data[mode]={"sourceBytesWithoutIds":len(text.encode()),"imageBytes":image.stat().st_size,
                            "accepted":accepts,"reads":reads,"parks":trace[-1]["channelParks"],"ms":[]}
                paths[mode]=compiler,image
            assert paths["previous-scalar"][1].read_bytes()==paths["current-scalar"][1].read_bytes()
            # Cycle the order to distribute warm-cache and machine-load effects.
            modes=list(paths)
            for rep in range(7):
                for mode in modes[rep%3:]+modes[:rep%3]:
                    compiler,image=paths[mode]
                    start=time.perf_counter_ns()
                    value=call(compiler,"run",image)
                    data[mode]["ms"].append((time.perf_counter_ns()-start)/1e6)
                    assert value.decode().strip()==wanted
            for d in data.values():
                d["medianMs"]=statistics.median(d["ms"])
            report["cases"][str(n)]={"expected":wanted,"modes":data}
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print("Three editions/representations, three scales, 63 checked timed runs.")


if __name__=="__main__":
    main()
