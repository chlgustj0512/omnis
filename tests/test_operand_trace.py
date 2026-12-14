"""Check dynamic data origins against independently specified program outcomes."""
import argparse
import io
import json
from pathlib import Path
import tempfile
import zipfile

from test_file_sites import ROOT, call, forms, sha
from test_files import fn, entry
from test_channels import cancelling, stream
from test_chunk_budget import retained
from source_fixture import fixed_id
from operand_history import explain, terms, select_inputs, named_terms


PRIOR = ROOT/"output/value-watch-0.23"
EXAMPLE = ROOT/"examples/files/계산한표식위치.omni"
FILES = ["--read-file", ROOT/"examples/files/인사.txt"]


def suite(exe, work, out):
    old = work/"archive.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    assert sha(old.read_bytes()) == json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    cases = {}
    def collect(name, source, want, opts=(), queries=(None,)):
        raw, pkg, image = forms(exe, work, name, source)
        archived = work/(name+"-old.obc")
        call(old, "build", pkg, archived)
        assert image.read_bytes() == archived.read_bytes()
        packed = work/(name+"-old.ons")
        call(old, "pack", packed, raw)
        assert pkg.read_bytes() == packed.read_bytes()
        for path in (raw, pkg, archived):
            assert call(old, "run", path, *opts).decode().strip() == want
            assert call(exe, "run", path, *opts) == call(old, "run", path, *opts)
            trace = call(exe, "trace-operands", path, *opts)
            result = json.loads(trace.splitlines()[-1])
            before = json.loads(call(old, "trace-files", path, *opts).splitlines()[-1])
            assert {k:v for k,v in result.items() if k != "operandDefinitions"} == before
            packets = [explain(io.BytesIO(trace), file_read=n) for n in queries]
            normalized = []
            for p in packets:
                assert p["artifactSha256"] == sha(path.read_bytes()) and p["captureSha256"] == sha(trace)
                steps = p["steps"]
                # In-memory lowering and portable code may choose different PCs.
                indexes = {r[0]: i for i,r in enumerate(steps)}
                normalized.append([(r[1], p["sites"][str(r[2])]["id"], r[4:6],
                                    [indexes[k] for k in r[6]], r[7:]) for r in steps])
            if path == raw: expected = normalized
            else: assert expected == normalized, (name, path)
            if path == pkg:
                saved = (trace, packets)
                if out and name == "computed":
                    (out/"computed.ons").write_bytes(pkg.read_bytes())
                    (out/"computed.operands.jsonl").write_bytes(trace)
                    (out/"second-offset.json").write_text(json.dumps(packets[1],ensure_ascii=False,indent=2),encoding="utf8")
        cases[name] = {"result":want, "originsComplete":[p["allDataOriginsTraced"] for p in saved[1]],
                       "fileObservations": before["fileObservations"]}
        return saved

    trace, packets = collect("computed", EXAMPLE.read_text(encoding="utf8"),
                             "성공(성공([있음(83), 있음(73), 있음(83)]))", FILES, (1,2,3))
    prior = 0
    for k, p in enumerate(packets):
        assert p["allDataOriginsTraced"] and p["fileRead"]["offset"] == (4,3,4)[k]
        graph = {r[0]:r for r in p["steps"]}
        def inputs(n):
            r = graph[n]
            if r[1] == "literal": return r[7]
            if r[1] == "math": return [r[7], *map(inputs,r[6])]
            assert len(r[6]) == 1
            return inputs(r[6][0])
        assert inputs(p["root"]) == ["+", ("1","0","1")[k], ["-","5","2"]]
        short = terms(p)
        assert len(short["steps"])==5 and short["captureSha256"]==p["captureSha256"]
        named = named_terms(p)
        refs = named_terms(p,event_refs=True)
        assert refs["root"]==f"e{short['root']}" and refs["captureSha256"]==p["captureSha256"]
        for numbered,tagged,r in zip(named["steps"],refs["steps"],short["steps"],strict=True):
            assert tagged["eventId"]==f"e{r[0]}" and numbered["eventId"]==r[0]
            assert tagged["site"]==r[2] and tagged["pc"]==r[3]
            if r[1]=="math":
                assert [tagged[n] for n in ("leftEventId","rightEventId")]==[f"e{v}" for v in r[6]]
            else: assert tagged["literalValue"]==r[7]
        for r in short["steps"]:
            assert graph[r[0]][1:6] == r[1:6] and graph[r[0]][7:] == r[7:]
        graph_full = graph
        graph = {r[0]:r for r in short["steps"]}
        assert inputs(short["root"]) == ["+", ("1","0","1")[k], ["-","5","2"]]
        graph = graph_full
        fields = select_inputs(p,["1","2.1","2.2"])["inputs"]
        assert [r["detail"] for r in fields] == [("1","0","1")[k],"5","2"]
        assert all(r["statement"]==p["sites"][str(graph[r["event"]][2])] for r in fields)
        path = "2-6-1-1-1" if k == 1 else "2-6-1-2-1"
        ids = {p["sites"][str(r[2])]["id"] for r in p["steps"] if r[1] == "write"}
        assert fixed_id(f"computed/0/{path}") in ids
        assert min(graph) > prior
        prior = max(graph)

    recursive = fn(1,"sumN",[("n","integer")],"integer",[
        "if value:n=0\n@-1 then\n@-1-1 return 0\n@-2 else\n@-2-1 return n+sumN(n:n-1)"])
    recursive += fn(2,"main",[],"integer",["return sumN(n:4)+sumN(n:1)"])
    _, (p,) = collect("recursive", recursive, "11")
    assert p["allDataOriginsTraced"] and max(r[5] for r in p["steps"]) == 6
    worker = fn(1,"body",[("n","integer")],"result<integer,text>",["return ok(n+1)"])
    task = fn(2,"main",[],"result<result<integer,task_reason<text>>,task.start_error>",[
        "const first value:propagate(task.start(body(n:3)))",
        "const second value:propagate(task.start(body(n:8)))","return ok(task.wait(second))"])
    _, (p,) = collect("two-workers", worker+task, "성공(성공(9))")
    assert p["allDataOriginsTraced"] and {r[7] for r in p["steps"] if r[1]=="literal"} == {"8","1"}
    assert any(r[1]=="math" and r[4]==2 for r in p["steps"])
    assert all(r[4]!=1 for r in p["steps"])
    big="123456789012345678901234567890123456789"
    _, (p,) = collect("wide-integer",fn(1,"main",[],"integer",["return "+big+"+1"]),str(int(big)+1))
    assert p["allDataOriginsTraced"] and any(r[1]=="literal" and len(r)==7 for r in p["steps"])
    limited = worker + fn(9,"main",[],"result<result<integer,task_reason<text>>,task.start_error>",[
        "const h value:propagate(task.start(body(n:1),0))", "return ok(task.wait(h))"])
    # The runtime supplies a resource stop; the never-executed sum has no edge.
    limitpath = work/"limited-input.omni"
    limitpath.write_text(limited,encoding="utf8")
    stopped = call(old,"run",limitpath).decode().strip()
    _, (p,) = collect("limited", limited, stopped)
    assert not p["allDataOriginsTraced"] and any(r[1]=="runtime-wait" and r[7]=="resource" for r in p["steps"])
    for mode in ("buffer","direct"):
        src = (ROOT/"examples/tasks/한칸전달.omni").read_text(encoding="utf8")
        if mode=="direct": src=src.replace("연결.열기<","연결.직접열기<")
        _, (p,) = collect(mode,src,"성공(7)")
        assert p["allDataOriginsTraced"]
        sent = [r for r in p["steps"] if r[1]=="send"]
        received = [r for r in p["steps"] if r[1]=="receive"]
        assert [r[6] for r in received] == [[r[0]] for r in sent] and len(sent)==2
        assert all(r[4]==1 for r in sent) and all(r[4]==0 for r in received)
    _, (p,) = collect("recovered",cancelling(True),"성공(성공(37))")
    assert p["allDataOriginsTraced"] and len([r for r in p["steps"] if r[1]=="receive"])==1
    _, (p,) = collect("stream",stream(12,True),f"성공(성공(성공({int.from_bytes(bytes(range(12)),'big')})))")
    assert p["allDataOriginsTraced"] and sum(r[1]=="send" for r in p["steps"])==12
    opaque = fn(1,"main",[],"integer",["var x type:integer value:9",
        "loop mode:each items:[2,3] name:item\n@-1 set target:x value:item","return x+1"])
    _, (p,) = collect("opaque-element",opaque,"4")
    assert not p["allDataOriginsTraced"] and any(r[1]=="boundary" and r[7]=="iter.next" for r in p["steps"])
    assert all(r[1]!="literal" or r[7]!="9" for r in p["steps"])
    early = fn(1,"body",[],"result<integer,text>",["const bad type:result<integer,text> value:err(\"stop\")",
        "const n value:propagate(bad)","return ok(n+99)"])+fn(2,"main",[],"result<integer,text>",["return body()"])
    _, (p,) = collect("propagated-failure",early,'실패("stop")')
    assert not any(r[1]=="math" for r in p["steps"])
    chunk = work/"large.bin"
    chunk.write_bytes(bytes(8192))
    source = retained(4096,True)
    temp = work/"budget-reference.omni"
    temp.write_text(source,encoding="utf8")
    opts = ["--read-file",chunk,"--chunk-bytes","4144"]
    baseline = call(old,"run",temp,*opts).decode().strip()
    _, packets = collect("parked-read",source,baseline,opts,(1,2,3))
    assert [p["fileRead"]["state"] for p in packets]==["data","park","error"]
    assert packets[1]["root"]==packets[2]["root"]

    rejected = []
    def reject(name, data, **query):
        try: explain(io.BytesIO(data), **query)
        except ValueError: rejected.append(name)
        else: raise AssertionError(name)
    rows = trace.splitlines(keepends=True)
    reject("truncated", b"".join(rows[:-1]))
    reject("wrong capture",trace,digest="0"*64)
    reject("unknown read",trace,file_read=4)
    reject("extra final",trace+rows[-1])
    reject("missing operation",b"".join(r for r in rows if not r.startswith(b"[5,")))
    reject("missing offset",b"".join(r for r in rows if b'"event":"offset"' not in r))
    for route in ("2.3","1.1",""):
        try: select_inputs(explain(io.BytesIO(trace),file_read=1),[route])
        except ValueError: rejected.append("invalid path "+repr(route))
        else: raise AssertionError(route)
    return {"runtime":sha(exe.read_bytes()),"previous":sha(old.read_bytes()),"cases":cases,"rejected":rejected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--report",type=Path)
    args = parser.parse_args()
    if args.out: args.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        report = suite(args.exe.resolve(),Path(d),args.out)
    path = args.report or (args.out/"verification.json" if args.out else None)
    if path: path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(f'Verified {len(report["cases"])} programs and {len(report["rejected"])} capture refusals.')
