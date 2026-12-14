"""Compare observed wait origins, native scheduling and old bytecode at the CLI boundary."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from source_fixture import fixed_id, pin
from test_tasks import WORK, BAD, COMBINED, entry
from test_task_scopes import func

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/ai_view"))
from wait_view import select_waits, ticket_facts
from trace_view import select_events


def run(exe, *args):
    return subprocess.run([exe, *args], capture_output=True, check=True, timeout=45).stdout


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rows(data):
    return list(map(json.loads, data.splitlines()))


def scaled(n):
    return WORK + entry("result<integer,task.start_error>", [
        "var s type:integer value:0",
        f"loop mode:times count:{n}\n3-3-1 const h value:propagate(task.start(work(n:3)))"
        "\n3-3-2 대조 값:task.wait(h)\n3-3-2-1 경우 패턴:성공(v)\n3-3-2-1-1 set target:s value:s+v"
        "\n3-3-2-2 경우 패턴:실패(e)\n3-3-2-2-1 return ok(0)",
        "return ok(s)"])


def cases():
    twice = """2 function twice
2-1 input h type:task<integer,text>
2-2 output result<integer,task_reason<text>>
2-3 return ok(propagate(task.wait(h)) + propagate(task.wait(h)))
"""
    start = "const h value:propagate(task.start(work(n:20)))"
    scope = func(1, "bad", "result<integer,text>", ['return err("원인")'])
    scope += func(2, "branch", "result<integer,task.start_error>", ["const h value:propagate(task.start(bad()))", "return ok(2)"])
    scope += entry("result<result<integer,task_reason<task.start_error>>,task.start_error>",
                   ["const h value:propagate(task.scope(branch()))", "return ok(task.wait(h))"])
    waiter = """2 function watcher
2-1 input h type:task<integer,text>
2-2 output result<integer,task_reason<text>>
2-3 return task.wait(h)
"""
    interrupted = WORK + waiter + entry("result<integer,task.start_error>", [
        "const h value:propagate(task.start(work(n:5000)))", "const w value:propagate(task.start(watcher(h:h)))",
        "var count0 type:integer value:0", "loop mode:times count:30\n3-5-1 set target:count0 value:count0+1",
        "const stopping value:task.cancel(w)", "return ok(count0)"])
    return {"dinner":(ROOT/"examples/tasks/저녁준비.omni").read_text(encoding="utf8"),
            "two-pcs":WORK+twice+entry(COMBINED,[start,"return ok(twice(h:h))"]),
            "failed":BAD+entry(COMBINED,["const h value:propagate(task.start(bad()))","return ok(task.wait(h))"]),
            "cancelled":WORK+entry(COMBINED,[start,"const stopping value:task.cancel(h)","return ok(task.wait(h))"]),
            "resource":WORK+entry(COMBINED,[start.replace("n:20))","n:20),0)"),"return ok(task.wait(h))"]),
            "child-failed":scope, "interrupted":interrupted, "no-waits":func(1,"main","integer",["return 7"]),
            **{f"size-{n}":scaled(n) for n in (1,16,96)}}


def verify(exe, work, out):
    previous = ROOT/"output/reference-edit-0.23"
    old = work/"previous.exe"
    with zipfile.ZipFile(previous/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    assert sha(old.read_bytes()) == json.loads((previous/"manifest.json").read_bytes())["executable"]
    report = {"executable":sha(exe.read_bytes()), "previous":sha(old.read_bytes()), "cases":{}}
    for name, program in cases().items():
        folder = work/name
        folder.mkdir()
        s, p, b = (folder/("case."+ext) for ext in ("omni","ons","obc"))
        s.write_bytes(pin(program,name,0,True).encode())
        run(exe,"pack",p,s)
        run(exe,"build",p,b)
        other = folder/"old.obc"
        run(old,"build",p,other)
        assert other.read_bytes() == b.read_bytes()
        expected = rows(run(old,"trace-tasks",s))
        terminal = {r["ticket"]:r["event"] for r in expected if r["event"] in
                    ("done","failed","cancelled","resource","child-failed")}
        sequence = [r for r in expected if r["event"] in ("park","read")]
        baseline = None
        for path in (s,p,b):
            original = run(old,"trace-tasks",path)
            assert run(exe,"trace-tasks",path) == original and rows(original) == expected
            raw = run(exe,"trace-waits",path)
            capture = rows(raw)
            assert capture[0]["artifactSha256"] == sha(path.read_bytes()) and capture[-1] == expected[-1]
            if path==p:
                assert capture[0]["packageRevision"] == json.loads(p.read_bytes())["revision"]
            else:
                assert "packageRevision" not in capture[0]
            sites = {r["site"]:r for r in capture if r["event"] == "site"}
            by_id = {fixed_id(f"{name}/0/{line.split()[0]}"):line for line in program.splitlines()
                     if line and line[0].isdigit()}
            events = [r for r in capture if r["event"] in ("park","read")]
            assert [{k:r[k] for k in ("event","actor","ticket")} for r in events] == sequence
            normalized = []
            for r in events:
                origin = sites[r["site"]]
                line = by_id[origin["id"]]
                assert "task.wait(" in line or "작업.기다림(" in line
                if r["event"] == "read":
                    assert r["outcome"] == terminal[r["ticket"]]
                normalized.append([r["event"],r["actor"],r["ticket"],line.split()[0],r.get("outcome")])
            if baseline is None:
                baseline = normalized
            assert baseline == normalized
            packet = select_waits(io.BytesIO(raw), "actor", 0, events=True, expected_digest=sha(raw))
            assert [e for _,e in packet["events"]] == [r for r in events if r["actor"]==0]
            if name == "dinner":
                assert [r[3] for r in normalized if r[0]=="read"] == ["2-4","2-6"]
            if name in ("child-failed","resource","cancelled","failed"):
                assert any(r.get("outcome")==name for r in events)
            if name == "two-pcs":
                reads = [r for r in events if r["event"]=="read"]
                assert len(reads)==2 and reads[0]["site"]==reads[1]["site"] and reads[0]["pc"]!=reads[1]["pc"]
            if name == "interrupted":
                blocked = select_waits(io.BytesIO(raw), "actor", 2)
                assert len(blocked["waits"])==1 and blocked["waits"][0]["parkWithoutRead"]
                unread = ticket_facts(select_waits(io.BytesIO(raw),"ticket",1))
                assert unread["parksWithoutRead"]==1 and unread["outcome"]=="unread"
                unused = ticket_facts(select_waits(io.BytesIO(raw),"ticket",2))
                assert "first" not in unused and unused["parks"]==unused["reads"]==0
            if name.startswith("size-"):
                size = int(name[5:])
                assert capture[-1]["value"] == f"성공({3*size})" and capture[-1]["started"]==size and len(sites)==1
            if path==p and out:
                (out/(name+".jsonl")).write_bytes(raw)
                if name=="dinner":
                    (out/"저녁준비.ons").write_bytes(p.read_bytes())
                # Expose the same program to the prior read-only tools.
                if name in ("dinner","two-pcs","interrupted","failed") or name.startswith("size-"):
                    export = folder/"canonical.omni"
                    run(old,"unpack",p,export)
                    ticket = int(name[5:]) if name.startswith("size-") else 2 if name=="dinner" else 1
                    author_path = {"dinner":"2-6","two-pcs":"2-3","interrupted":"2-3","failed":"3-3"}.get(name,"3-3-2")
                    uid = fixed_id(f"{name}/0/{author_path}")
                    shown_path = next(line.split()[0] for line in export.read_text(encoding="utf8").splitlines() if uid in line)
                    wanted = {"path":shown_path,"parks":1,"reads":2 if name=="two-pcs" else 0 if name=="interrupted" else 1,
                              "outcome":"unread" if name=="interrupted" else "failed" if name=="failed" else "done"}
                    matching = [e for e in events if e["ticket"]==ticket]
                    assert [(e["event"],e.get("outcome")) for e in matching]==[("park",None)]+[("read",wanted["outcome"])]*wanted["reads"]
                    assert all(sites[e["site"]]["path"]==wanted["path"] for e in matching)
                    control = {"events":select_events(original,[ticket]), "source":run(old,"show",p,"--lang","en","--compact").decode("utf8")}
                    (out/(name+"-control.json")).write_text(json.dumps({"ticket":ticket,"wanted":wanted,"control":control},ensure_ascii=False),encoding="utf8")
        report["cases"][name] = {"result":expected[-1], "observations":len(sequence), "obcSha256":sha(b.read_bytes())}
    libsrc,lib,lock,consumer,image = [work/name for name in ("lib.omni","lib.ons","test.lock","main.omni","linked.obc")]
    helper = ("1 function lookup module:M visibility:public\n1-1 input h type:task<integer,text>\n"
              "1-2 output result<integer,task_reason<text>>\n1-3 return task.wait(h)\n")
    libsrc.write_bytes(pin(helper,"wait-lib",0,True).encode())
    consumer.write_bytes((WORK+entry(COMBINED,["const h value:propagate(task.start(work(n:20)))",
                                              "return ok(A::lookup(h:h))"])).encode())
    run(exe,"pack",lib,libsrc)
    run(exe,"lock",lock,lib,"M","A")
    run(exe,"link",image,lock,consumer,lib)
    capture = rows(run(exe,"trace-waits",image))
    mapping = [r for r in capture if r["event"]=="site"]
    assert len(mapping)==1 and mapping[0]["unit"]==1 and mapping[0]["id"]==fixed_id("wait-lib/0/1-3")
    assert capture[-1]==rows(run(old,"trace-tasks",image))[-1]
    report["linkedOrigin"] = mapping[0]
    source = ROOT/"examples/files/읽기인계.omni"
    args = (source,"--read-file",ROOT/"examples/files/인사.txt")
    trace = rows(run(exe,"trace-waits",*args))
    assert trace[-1]==rows(run(old,"trace-tasks",*args))[-1]
    assert all("id" not in r for r in trace if r["event"]=="site")
    report["fileGrantResult"] = trace[-1]
    if out:
        args = [sys.executable,"-X","utf8",ROOT/"experiments/ai_view/wait_view.py",out/"dinner.jsonl","--ticket","2","--events"]
        exact = subprocess.run([*args,"--artifact",out/"저녁준비.ons"],capture_output=True,check=True)
        assert [v[1]["event"] for v in json.loads(exact.stdout)["events"]] == ["park","read"]
        wrong = subprocess.run([*args,"--artifact",source],capture_output=True)
        assert wrong.returncode==2 and not wrong.stdout and b"program file changed" in wrong.stderr
    return report


def invalid():
    h = {"event":"capture","format":"omnis-waits/1","artifactSha256":"0"*64}
    s = {"event":"site","site":1,"unit":0,"path":"1-2","line":2}
    p = {"event":"park","actor":0,"ticket":1,"site":1,"pc":4}
    r = {**p,"event":"read","outcome":"failed"}
    end = {"event":"result","started":1,"waits":1,"value":"7"}
    for sample, field, number, fingerprint in [
            ([h,s,p],"actor",0,None), ([h,s,s,end],"actor",0,None), ([h,p,end],"actor",0,None),
            ([h,s,p,end],"ticket",2,None), ([h,s,p,r,end],"actor",0,"1"*64),
            ([h,s,p,{**r,"pc":5},end],"actor",0,None), ([h,s,p,r,end,r],"actor",0,None),
            ([h,s,p,r,{**r,"outcome":"done"},end],"actor",0,None)]:
        try:
            select_waits([json.dumps(row).encode()+b"\n" for row in sample], field, number, expected_digest=fingerprint)
        except ValueError:
            continue
        raise AssertionError(sample)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", nargs="?", type=Path, default=ROOT/"build/omnis.exe")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    invalid()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        report = verify(args.exe.resolve(), Path(tmp), args.out)
    if args.out:
        (args.out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(report["cases"]), "programs x 3 formats matched the archived scheduler; rejected 8 invalid lookups.")
