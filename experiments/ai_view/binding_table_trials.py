"""Paired lookup-and-rename tasks. Both layouts carry the complete same-language receipt."""
import argparse
import ast
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from benchmark import Counts, measure
from binding_table import FIELD_USAGE_GUIDE, TARGET_TABLE_GUIDE, expand_targets, field_usage, target_table
from call_site_trials import main as trials
from compare import wire
from omnis_view import EXE, ROOT, native
from source_batch_python import positions
from source_bindings import SourceIndex, facts, inspect

sys.path.insert(0, str(ROOT / "tests"))
from source_fixture import pin


OUT = ROOT / "output/binding-view-0.23"
FEATURES = ("omnis-inline", "omnis-table", "python-inline", "python-table")
QUERIES = ("omnis-query", "python-query")
RULE = ("Look up the requested occurrence among field reads in source order. Return its declaration path as path "
        "and the number of field reads in THIS statement that refer to the same declaration as uses. "
        "The tool will verify both and rename only the selected field in a candidate.")
SCHEMA = {"type":"object","properties":{"path":{"type":"string"},"uses":{"type":"integer"}},
          "required":["path","uses"],"additionalProperties":False}


@dataclass(frozen=True)
class Case:
    functions: int
    order: tuple
    occurrence: int
    position: tuple[str,str] | None = None


CASES = {"small":Case(2, (1,0,1), 2),
         "medium":Case(32, (1,0,0,1,0,1,0), 4),
         "large":Case(97, (0,1,0,0,1,1,0,1,0,0,1,0,1,0,0), 11)}
TYPES, ARGS = ("홈", "원정"), ("home", "away")
NEW_NAME = "검토점수"


def programs(case, key):
    expr = "+".join(ARGS[n] + ".점수" for n in case.order)
    omni = ("1 record 홈\n1-1 field 점수 type:integer\n2 record 원정\n2-1 field 점수 type:integer\n"
            "3 function score\n3-1 input home type:홈\n3-2 input away type:원정\n3-3 output integer\n"
            f"3-4 return {expr}\n4 function main\n4-1 output integer\n4-2 return score(home:홈(점수:4),away:원정(점수:11))\n")
    py = ("from dataclasses import dataclass\n@dataclass\nclass 홈:\n    점수: int\n"
          "@dataclass\nclass 원정:\n    점수: int\n"
          f"def score(home:홈,away:원정) -> int:\n    return {expr}\n"
          "def main() -> int:\n    return score(홈(4),원정(11))\n")
    if case.position:
        om_index,py_index = case.position
        selected = expr.replace("home.","picked.")
        omni = omni.replace(f"3-4 return {expr}\n",
            f"3-4 match [home][{om_index}]\n3-4-1 case some(picked)\n3-4-1-1 return {selected}\n"
            "3-4-2 case none\n3-4-2-1 return 0\n")
        py = py.replace(f"    return {expr}\n",
            f"    position = {py_index}\n    items = [home]\n"
            "    if not 1 <= position <= len(items):\n        return 0\n"
            f"    picked: 홈 = items[position-1]\n    return {selected}\n")
    for i in range(5, 5 + case.functions-2):
        omni += f"{i} function f{i}\n{i}-1 output integer\n{i}-2 return {i}\n"
        py += f"def f{i}() -> int:\n    return {i}\n"
    return pin(omni, "binding-table/" + key, 0, True), py


def python_lookup(raw, file, statement="3-4"):
    """Fixture control for two dataclasses and explicitly typed, local receivers."""
    module = ast.parse(raw)
    declarations = [n for n in module.body if isinstance(n, ast.ClassDef)]
    fn, = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "score"]
    classes = {c.name:(str(i) + "-1", c.body[0].target) for i,c in enumerate(declarations, 1)}
    params = {a.arg:(f"3-{i}", a.annotation.id,"input") for i,a in enumerate(fn.args.args, 1)}
    for local in fn.body:
        if isinstance(local,ast.AnnAssign):
            params[local.target.id] = (statement.rsplit("-",1)[0],local.annotation.id,"local")
    rows, edits = [], {}
    for access in sorted((n for n in ast.walk(fn.body[-1]) if isinstance(n, ast.Attribute)),
                         key=lambda n:(n.lineno,n.col_offset)):
        var = access.value
        param, typ, binding_kind = params[var.id]
        path, target = classes[typ]
        assert isinstance(var, ast.Name) and target.id == access.attr
        begin, end = positions(raw, var)
        field_end = positions(raw, access)[1]
        edits.setdefault(path, (target, []))[1].append(access)
        for kind, name, address, start, stop, role in (
            (binding_kind, var.id, param, begin, end, "read"),
            ("field", access.attr, path, field_end-len(access.attr.encode()), field_end, "field")):
            assert raw[start:stop].decode() == name
            rows.append({"role":role,"range":[start,stop],"labelEnd":stop,"raw":name,"state":"found",
                         "declaration":{"source":0,"path":address,"kind":kind,"name":name}})
    stamp = sha256(raw).hexdigest()
    return {"review":stamp,"sources":[{"file":file,"sha256":stamp}],"statement":statement,
            "status":"inspected","bindings":rows}, module, edits


def execute_python(module):
    env = {}
    exec(compile(module, "<binding-table-control>", "exec"), env)
    return env["main"]()


def fixtures(folder, cases=CASES):
    views = {mode:{} for mode in (*FEATURES,*QUERIES)}
    events, hosts, checks = {}, {}, {}
    for key, case in cases.items():
        statement = "3-4-1-1" if case.position else "3-4"
        source = folder / (key + ".omni")
        pkg = source.with_suffix(".ons")
        om, py = programs(case, key)
        raw = py.encode()
        source.write_bytes(om.encode())
        native("pack", pkg, source)
        doc = json.loads(pkg.read_bytes())
        assert sum(n["kind"] == "function" for n in doc["nodes"]) == case.functions
        expected = sum((4,11)[i] for i in case.order)
        assert int(native("run", pkg, "main")) == execute_python(ast.parse(raw)) == expected
        # Independent production resolver chooses the field ID for each read.
        index = SourceIndex(facts([source]))
        ret = index.path[0,statement].number
        references = sorted((r for r in facts([source], oracle=True)
                             if r[0] == "use" and r[1] == ret and r[6] == "field"), key=lambda r:r[3])
        chosen = index.nodes[references[case.occurrence-1][-1]]
        target_path = f"{case.order[case.occurrence-1]+1}-1"
        uses = sum(r[-1] == chosen.number for r in references)
        assert chosen.path == target_path and uses == case.order.count(case.order[case.occurrence-1])
        checks[key] = pkg, doc, chosen.identity, target_path, uses, raw, expected, source

        def lookup_omnis():
            report, code = inspect([source], statement)
            assert code == 0 and report["sources"][0]["sha256"] == sha256(om.encode()).hexdigest()
            # The client shows a workspace-relative filename in both conditions.
            report["sources"][0]["file"] = source.name
            return report

        for language in ("omnis","python"):
            lookup = lookup_omnis if language == "omnis" else lambda:python_lookup(raw,key+".py",statement)[0]
            for style in ("inline","table","query"):
                mode = language + "-" + style
                def get_view():
                    data = lookup()
                    if style == "query":
                        return field_usage(data, case.occurrence)
                    return target_table(data) if style == "table" else data
                samples = []
                for _ in range(3):
                    data, sample = measure(get_view)
                    samples.append(sample)
                hosts[mode,key] = samples
                views[mode][key] = data
                if style != "query":
                    assert expand_targets(data) == views[language+"-inline"][key]
                events[mode,key] = [{"request":{"tool":"source_bindings","source":data["sources"][0]["file"],
                                                "statement":statement,"view":style},"response":data}]
                if style == "query":
                    events[mode,key][0]["request"]["fieldOccurrence"] = case.occurrence
        assert [r["declaration"]["path"] for r in views["omnis-inline"][key]["bindings"]] == [
            r["declaration"]["path"] for r in views["python-inline"][key]["bindings"]]

    def verify(mode, answer, key):
        pkg, original, uid, path, count, raw, expected, source = checks[key]
        if (type(answer) is not dict or set(answer) != {"path","uses"} or type(answer["path"]) is not str
                or type(answer["uses"]) is not int or answer["path"] != path or answer["uses"] != count):
            raise ValueError("Check the requested occurrence and the number of field reads with its exact declaration.")
        if mode.startswith("python"):
            report, tree, edits = python_lookup(raw, key+".py",views[mode][key]["statement"])
            assert report["review"] == views[mode][key]["review"]
            field, accesses = edits[answer["path"]]
            assert len(accesses) == count
            field.id = NEW_NAME
            for access in accesses:
                access.attr = NEW_NAME
            assert execute_python(tree) == expected
            revision = sha256(ast.unparse(tree).encode()).hexdigest()
        else:
            assert sha256(source.read_bytes()).hexdigest() == views[mode][key]["review"]
            snapshot = expand_targets(views[mode][key])
            rows = snapshot.get("bindings", [snapshot.get("selection")])
            selected_ids = {r["declaration"]["id"] for r in rows
                            if r["role"] == "field" and r["declaration"]["path"] == answer["path"]}
            selected_id, = selected_ids
            assert selected_id == uid
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                candidate = Path(temp)/"candidate.ons"
                image = candidate.with_suffix(".obc")
                native("patch", pkg, original["revision"], candidate, selected_id, "name", NEW_NAME)
                changed = json.loads(candidate.read_bytes())
                old, new = ({n["id"]:n for n in version["nodes"]} for version in (original, changed))
                assert changed["packageId"] == original["packageId"] and old.keys() == new.keys()
                assert [k for k in old if old[k] != new[k]] == [uid]
                assert new[uid]["attributes"]["name"] == NEW_NAME and json.loads(pkg.read_bytes()) == original
                native("build", candidate, image)
                assert int(native("run", candidate,"main")) == int(native("run", image,"main")) == expected
                revision = changed["revision"]
        return {"verified":True,"renamed":path,"uses":count,"output":expected,"revision":revision}

    for key in cases:
        for mode in FEATURES:
            verify(mode, {"path":checks[key][3],"uses":checks[key][4]}, key)
    return views, events, hosts, verify


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--model", choices=["qwen2.5-coder:7b","llama3.1:8b"])
    p.add_argument("--replay", action="store_true")
    p.add_argument("--selection-view", action="store_true", help="score the direct ordinal query on the same model tasks")
    p.add_argument("--explain-selection", action="store_true", help="also explain the two fields to read in the ordinal query")
    args = p.parse_args()
    if args.replay and not args.model:
        p.error("--replay requires --model")
    if args.selection_view and not args.model:
        p.error("--selection-view requires --model")
    if args.explain_selection and not args.selection_view:
        p.error("--explain-selection requires --selection-view")
    dest = args.out / (args.model.replace(":","-") if args.model else "")
    if args.selection_view:
        dest = dest.parent/("field-query-guide" if args.explain_selection else "field-query")/dest.name
    if args.model and not args.replay and any((dest / name).exists() for name in ("tasks.jsonl","config.json")):
        p.error("Choose a new output directory to preserve earlier trials.")
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as work:
        views, events, hosts, verify = fixtures(Path(work))
        if not args.model:
            count = Counts()
            report = {"runtimeSha256":sha256(EXE.read_bytes()).hexdigest(),"sizes":{}}
            for key,case in CASES.items():
                om, py = programs(case,key)
                report["sizes"][key] = {"functions":case.functions,"fieldReads":len(case.order),
                    "fullSourceTokens":{"omnisPinned":count(om),"pythonTyped":count(py)},"views":{
                    mode:{"tokens":count(wire(views[mode][key])),"hostSamples":hosts[mode,key],
                          "originalEqualsExpanded":expand_targets(views[mode][key]) == views[mode.split("-")[0]+"-inline"][key]}
                    for mode in FEATURES}}
                direct = {}
                for mode in QUERIES:
                    data = views[mode][key]
                    assert data["status"] == "inspected" and data["count"]["state"] == "exact"
                    answer = {"path":data["selection"]["declaration"]["path"],"uses":data["count"]["known"]}
                    receipt, host = measure(lambda:verify(mode, answer, key))
                    trace = [*events[mode,key], {"request":{"tool":"verify_rename","review":data["review"],
                             "name":NEW_NAME,"answer":answer},"response":receipt}]
                    direct[mode] = {"modelCalls":0,"wire":trace,"tokens":count(wire(trace)),"context":count(wire(data)),
                                    "editRequest":count(wire(trace[1]["request"])),"verifyHostSample":host,
                                    "hostSamples":hosts[mode,key]}
                report["sizes"][key]["direct"] = direct
            (dest/"measurements.json").write_text(json.dumps(report,indent=2),encoding="utf8")
            print("PASS 12 reference edits and 6 direct query edits, checked candidates and reversible tables")
            return
        tasks = {k:(f"Read field occurrence {c.occurrence} counting from 1. Rename the field it refers to "
                    f"to {NEW_NAME}. Give the declaration path and how many field reads in this statement refer to it.", k)
                 for k,c in CASES.items()}
        trials(dest,args.replay,prepare=lambda:(views,verify,{}), tasks=tasks, modes=QUERIES if args.selection_view else FEATURES,
               per_task_view=True, protocol_for=lambda mode,view:(
                   RULE + (FIELD_USAGE_GUIDE if args.explain_selection else TARGET_TABLE_GUIDE if mode.endswith("-table") else ""),SCHEMA),
               query_for=lambda mode:{},opening_events_for=lambda mode,key:list(events[mode,key]),
               model_name=args.model,python_source="",
               condition="Known source statement, exact same-language context, two seeds, one retry, static field rename; Python uses fixture AST paths and has no persistent IDs.")


if __name__ == "__main__":
    main()
