"""Matched search-to-edit benchmark. The correct location is used only by the scorer."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import random
import re
import statistics
import subprocess
import tempfile
import unicodedata

from benchmark import Counts, measure
from compare import PythonWindow, Trial, run_py, wire
from fixtures import fixtures, held_out, package
from model_trials import MODEL, OPTIONS, api
from named_literal import replace
from omnis_view import EXE, Window, function_window, native, parse_reply


RULE = ('Edit one integer literal in the given project. Use one JSON action per turn. '
        'list: {"op":"list"} optionally with module and/or prefix (function name prefix). '
        'open: {"op":"open","name":"exact function name"} optionally with module. '
        'all: {"op":"all"} shows all source. '
        'edit: {"op":"edit","row":"label after #","old":1,"new":2}. '
        'Only labels from the latest displayed source are editable. If unsure of a name, list functions. '
        'You have five actions. An edit is checked and executed. Each reply gets the latest tool result.')
LIMIT = 5
NAMED_RULE = (' You may also use {"op":"replace","name":"exact function name","old":1,"new":2}, '
              'optionally with a separate module. This tool finds a unique matching literal in that function. '
              'It needs no row label or open action. If multiple occurrences match, inspect the code and edit a row.')
CASES = ["nested-if", "integer-loop", "tasks", "module-tie", "function-tie"]
QUESTIONS = {
    "tasks": "The dinner program makes 부대찌개 by adding one unit to 라면. Use four extra units instead. Keep 파스타 unchanged.",
    "module-tie": "In the 경기 scoring rules, change the two bonus points to five. Leave 훈련 and the players' base scores untouched.",
}


class Tools:
    def __init__(self, case, pkg, language):
        self.case, self.pkg, self.language = case, pkg, language
        self.addresses = {}
        self.view = None
        self.functions = []
        if language == "python":
            self.view = PythonWindow(case.python, case.entry, whole=True)
            self.functions = [(file, node) for file, source in case.python.items()
                              for node in ast.parse(source).body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        self.revision = (self.view.revision if language == "python" else json.loads(pkg.read_bytes())["revision"])

    def list_functions(self, module, prefix):
        if self.language == "python":
            return [[Path(f).stem, n.name] for f, n in self.functions
                    if (module is None or Path(f).stem == module) and n.name.startswith(prefix or "")]
        opts = ["--kind", "function"]
        if module is not None:
            opts.extend(["--module", module])
        if prefix:
            opts.extend(["--prefix", prefix])
        found = json.loads(native("find", self.pkg, *opts))
        if found["revision"] != self.revision:
            raise ValueError("stale project")
        decls = [r["declaration"] for r in found["matches"]]
        return [[d.get("module", ""), d["name"]] for d in decls]

    def read(self, name=None, module=None):
        if self.language == "omnis":
            self.view = (Window(self.pkg, None) if name is None else function_window(self.pkg, name, module))
            if self.view.revision != self.revision:
                raise ValueError("stale project")
            code = []
            addresses = {}
            for line in self.view.text.splitlines():
                body, marker, uid = line.rpartition("  #")
                if marker and uid in self.view.rows:
                    path = body.split(" ", 1)[0]
                    line = body + "  #" + path
                    addresses[path] = uid
                code.append(line)
        else:
            limits = {}
            if name is not None:
                matches = [(f, n) for f, n in self.functions if n.name == name and
                           (module is None or Path(f).stem == module)]
                if len(matches) != 1:
                    raise ValueError("choose one matching function: " + wire([[Path(f).stem,n.name] for f,n in matches]))
                file, func = matches[0]
                limits[file] = (func.lineno, func.end_lineno)
            else:
                limits = {f:(1, len(s.splitlines())) for f,s in self.case.python.items()}
            code, addresses = [], {}
            by_line = {(f,n.lineno): uid for uid,(f,n) in self.view.rows.items()}
            for file,(start,end) in limits.items():
                code.append("# " + file)
                lines = self.case.python[file].splitlines()
                for i in range(start, end+1):
                    line = lines[i-1]
                    if (uid := by_line.get((file,i))) is not None:
                        key = f"{file}/{i}"
                        line += "  #" + key
                        addresses[key] = uid
                    code.append(line)
        self.addresses = addresses
        return {"code":"\n".join(code)}

    def lookup(self, act):
        op = act.get("op")
        if op == "all" and set(act) == {"op"}:
            return self.read()
        allowed = {"open":{"name","module"}, "list":{"module","prefix"}}
        if op not in allowed or set(act)-{"op"}-allowed[op]:
            raise ValueError("invalid lookup fields")
        args = {k:unicodedata.normalize("NFC",v) for k,v in act.items() if k != "op" and type(v) is str}
        if len(args)+1 != len(act):
            raise ValueError("names must be strings")
        if op == "list":
            return {"functions":self.list_functions(args.get("module"), args.get("prefix"))}
        if not args.get("name"):
            raise ValueError("open requires a name")
        return self.read(args["name"], args.get("module"))

    def edit(self, act, dest):
        if set(act) != {"op","row","old","new"} or type(act["row"]) is not str or act["row"] not in self.addresses:
            raise ValueError("choose an editable row in the displayed source")
        key = self.addresses[act["row"]]
        change = {"window":self.view.ticket, "row":key, "old":act["old"], "new":act["new"]}
        if self.language == "omnis":
            receipt = self.view.publish(change, dest, expected_output=self.case.after, entry=self.case.entry)
            image = dest.with_suffix(".obc")
            native("build",dest,image)
            value = native("run",image,self.case.entry).strip()
            assert value == self.case.after and receipt["node"] == key
        else:
            files = self.view.apply(change)
            value = run_py(files,self.case.entry)
            expected = self.case.py_after or self.case.after
            if value != expected:
                raise ValueError(f"expected {expected}, observed {value}")
        return key, value

    def by_name(self, act, dest):
        if set(act) not in ({"op","name","old","new"},{"op","name","module","old","new"}):
            raise ValueError("supply name, old, new and optionally module")
        if (type(act["name"]) is not str or ("module" in act and type(act["module"]) is not str)
                or type(act["old"]) is not int or type(act["new"]) is not int):
            raise ValueError("function and module must be names, and old and new must be integers")
        name = unicodedata.normalize("NFC",act["name"])
        module = unicodedata.normalize("NFC",act["module"]) if "module" in act else None
        if self.language == "omnis":
            replace(self.pkg,dest,name,act["old"],act["new"],module=module,base=self.revision,
                    expected_output=self.case.after,entry=self.case.entry)
            before,after = [json.loads(p.read_bytes()) for p in (self.pkg,dest)]
            changed, = [n["id"] for n,m in zip(before["nodes"],after["nodes"],strict=True) if n!=m]
            image = dest.with_suffix(".obc")
            native("build",dest,image)
            output = native("run",image,self.case.entry).strip()
            assert output == self.case.after
            return changed,output
        matches = [(f,n) for f,n in self.functions if n.name==name and (module is None or Path(f).stem==module)]
        if len(matches) != 1:
            raise ValueError("choose one matching function: " + wire([[Path(f).stem,n.name] for f,n in matches]))
        file, function = matches[0]
        # This control's fixtures contain only nonnegative editable integer atoms.
        # Count other integer occurrences (including loop bounds) before accepting.
        values = [n for n in ast.walk(function) if isinstance(n,ast.Constant)
                  and type(n.value) is int and n.value==act["old"]]
        if len(values)!=1:
            raise ValueError("expected exactly one occurrence in this function")
        n = values[0]
        uid = f"{file}/{n.lineno}/{n.col_offset}"
        files = self.view.apply({"window":self.view.ticket,"row":uid,"old":act["old"],"new":act["new"]})
        output = run_py(files,self.case.entry)
        expected = self.case.py_after or self.case.after
        if output != expected:
            raise ValueError(f"expected {expected}, observed {output}")
        return uid,output


def session(case, pkg, language, mode, answer, seed, *, replay=None, named=False):
    service = Tools(case,pkg,language)
    goal = QUESTIONS.get(case.name, case.task)
    result_value = (case.py_after or case.after) if language == "python" else case.after
    goal += f" The entry {case.entry} must return {result_value}."
    previous = []
    initial = {"op":"all"} if mode == "full" else None
    packet = service.lookup(initial) if initial else {"ready":True}
    events = []
    success = False
    with tempfile.TemporaryDirectory() as work:
        for index in range(LIMIT):
            data = {"language":language, "task":goal, "history":previous.copy(), "latest":packet}
            messages = [{"role":"system","content":RULE + (NAMED_RULE if named else "")}, {"role":"user","content":wire(data)}]
            if replay is None:
                res = api("/api/chat", {"model":MODEL,"messages":messages,"format":"json","stream":False,
                           "keep_alive":"15m","options":{**OPTIONS,"seed":seed}})
                raw = res["message"]["content"]
                usage = {k:res[k] for k in ("prompt_eval_count","eval_count","total_duration","done_reason")}
            else:
                saved = replay[index]
                assert data == saved["input"]
                raw, usage = saved["reply"], saved["usage"]
            try:
                act = parse_reply(raw)
                if not isinstance(act,dict) or not isinstance(act.get("op"),str):
                    raise ValueError("expected an action")
                if act["op"] == "edit" or (named and act["op"] == "replace"):
                    edit = service.by_name if act["op"]=="replace" else service.edit
                    key, value = edit(act,Path(work)/f"{index}.ons")
                    success = key == answer and act["new"] == case.new
                    packet = {"verified":success, "output":value}
                    if not success:
                        packet["reason"] = "a different statement was changed"
                else:
                    packet = service.lookup(act)
            except (ValueError, TypeError) as exc:
                diagnostic = re.search(r"\bE_[A-Z_]+:", str(exc))
                packet = {"error":diagnostic[0][:-1] if diagnostic else str(exc)}
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                packet = {"error":"candidate execution failed or timed out"}
            events.append({"input":data,"reply":raw,"usage":usage,"result":packet})
            previous.append(raw)
            if success:
                break
    return {"case":case.name,"language":language,"mode":mode,"seed":seed,"events":events,"success":success,
            "initial":initial,"revision":service.revision}


def summarize(records,count,rule):
    summary = {}
    for lang in ("omnis","python"):
        for mode in ("full","search"):
            rows = [r for r in records if (r["language"],r["mode"]) == (lang,mode)]
            wins = sum(r["success"] for r in rows)
            steps = [e for r in rows for e in r["events"]]
            tokens = sum(e["usage"]["prompt_eval_count"] + e["usage"]["eval_count"] for e in steps)
            # Count the initial response, each query/reply, final receipt and shared rule once per session.
            traffic = []
            for row in rows:
                first = row["events"][0]["input"]
                wire_items = [rule,first["task"],first["language"],row["initial"],first["latest"]]
                for e in row["events"]:
                    wire_items.extend([e["reply"],e["result"]])
                traffic.append(count(wire(wire_items)))
            edit_attempts = 0
            for step in steps:
                try:
                    command = parse_reply(step["reply"])
                except ValueError:
                    continue
                edit_attempts += isinstance(command,dict) and command.get("op") in ("edit","replace")
            summary[lang+"-"+mode] = {"runs":len(rows),"verified":wins,"model_calls":len(steps),"model_tokens":tokens,
                "model_tokens_per_success":tokens/wins if wins else None,
                "serialized_per_success":{k:sum(v[k] for v in traffic)/wins if wins else None for k in traffic[0]},
                "failed_edits":edit_attempts-wins,
                "median_seconds":statistics.median(r["timing"]["wall_ms"]/1000 for r in rows),
                "peak_sampled_host_bytes":max(r["timing"]["sampled_process_tree_rss_max"] for r in rows)}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--named",action="store_true",help="also allow uniquely constrained edits by named function")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    path = args.out/"trials.jsonl"
    records = list(map(json.loads,path.read_bytes().splitlines())) if path.exists() else []
    done = {(r["case"],r["language"],r["mode"],r["seed"]):r for r in records}
    assert len(done) == len(records)
    cfgfile = args.out/"config.json"
    cases = {c.name:c for c in fixtures()+held_out() if c.name in CASES}
    seeds = [17,29]
    sha = lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    rule = RULE + (NAMED_RULE if args.named else "")
    config = {"model":MODEL,"options":OPTIONS,"rule":rule,"seeds":seeds,"cases":CASES,"limit":LIMIT,
              "executable_sha256":sha(EXE),"sources":{n:sha(Path(__file__).with_name(n)) for n in
                                              ("discovery_trials.py","compare.py","omnis_view.py","fixtures.py","model_trials.py","named_literal.py")}}
    if args.replay:
        config["installed_model"] = json.loads(cfgfile.read_bytes())["installed_model"]
    else:
        config["installed_model"] = next(m for m in api("/api/tags")["models"] if m["name"] == MODEL)
    if cfgfile.exists() and json.loads(cfgfile.read_bytes()) != config:
        raise ValueError("changed runtime or protocol; select a fresh output directory")
    if not args.replay:
        cfgfile.write_text(wire(config), encoding="utf8")
        api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                         "stream":False,"format":"json","options":OPTIONS})
    with tempfile.TemporaryDirectory() as folder:
        fixtures_by_name = {}
        answers = {}
        for case in cases.values():
            work = Path(folder)/case.name
            work.mkdir()
            pkg = package(case,work)
            fixtures_by_name[case.name] = pkg
            for lang,arm in (("omnis","omnis-uuid"),("python","python-location")):
                answers[case.name,lang] = Trial(case,pkg,arm,whole=True).correct["row"]
        for seed in seeds:
            jobs = [(c,lang,mode,seed) for c in CASES for lang in ("omnis","python") for mode in ("full","search")]
            random.Random(seed).shuffle(jobs)
            for job in jobs:
                name, lang, mode, seed = job
                if not args.replay and job in done:
                    continue
                prior = done[job]["events"] if args.replay else None
                row,timing = measure(lambda:session(cases[name],fixtures_by_name[name],lang,mode,answers[name,lang],seed,
                                                    replay=prior,named=args.named))
                if args.replay:
                    assert row == {k:v for k,v in done[job].items() if k != "timing"}
                else:
                    row["timing"] = timing
                    with path.open("a",encoding="utf8",newline="\n") as stream:
                        stream.write(wire(row)+"\n")
                    records.append(row)
                    print(*job,row["success"],len(row["events"]),flush=True)
    assert len(records) == len(CASES)*8
    report = summarize(records,Counts(),rule)
    summary = args.out/"summary.json"
    if args.replay:
        assert report == json.loads(summary.read_bytes())
    else:
        summary.write_text(json.dumps(report,indent=2),encoding="utf8")
    print("Verified sessions:",len(records))


if __name__ == "__main__":
    main()
