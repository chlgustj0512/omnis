"""Common editing, counting and verification rules. Python fixtures are trusted local inputs."""
import ast
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from omnis_view import LiteralMismatch, Window, native


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def joined(files):
    if len(files) == 1:
        return next(iter(files.values()))
    return "".join(f"# {name}\n{body}\n" for name, body in files.items())


def py_revision(files):
    return hashlib.sha256(wire(sorted(files.items())).encode()).hexdigest()


def closure(files, entry):
    tree = ast.parse(files["main.py"])
    # Only prune the known straight-line/function corpus, never imported or dynamic code.
    if len(files) > 1 or any(not isinstance(n, ast.FunctionDef) for n in tree.body):
        return None
    funcs = {fn.name: fn for fn in tree.body}
    builtins = {"range"}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Attribute, ast.Import, ast.ImportFrom, ast.Lambda, ast.Global, ast.Nonlocal)):
            return None
        if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Name) or n.func.id not in funcs.keys() | builtins):
            return None
    found, todo = set(), [entry]
    while todo:
        key = todo.pop()
        if key in found:
            continue
        found.add(key)
        todo.extend(n.id for n in ast.walk(funcs[key]) if isinstance(n, ast.Name) and n.id in funcs)
    return {i for k in found for i in range(funcs[k].lineno, funcs[k].end_lineno + 1)}


def run_py(files, entry):
    with tempfile.TemporaryDirectory() as folder:
        for name, source in files.items():
            (Path(folder) / name).write_bytes(source.encode())
        script = ("import asyncio,importlib,inspect,sys;sys.path.insert(0,sys.argv[1]);"
                  "x=getattr(importlib.import_module('main'),sys.argv[2])();"
                  "print(asyncio.run(x) if inspect.isawaitable(x) else x)")
        return subprocess.check_output([sys.executable, "-IBX", "utf8", "-c", script, folder, entry],
                                       timeout=20).decode().strip()


class PythonWindow:
    def __init__(self, files, entry, short=False, whole=False):
        self.files = files.copy()
        self.revision = py_revision(files)
        self.ticket = secrets.token_hex(8) if short else self.revision
        self.rows = {}
        lines = None if whole else closure(files, entry)
        self.scope = "whole" if lines is None else "static-closure"
        parts, plain = [], []
        for name, source in files.items():
            raw = source.splitlines()
            labels = {}
            for n in ast.walk(ast.parse(source)):
                if not isinstance(n, (ast.Return, ast.Assign, ast.AnnAssign)):
                    continue
                value = n.value
                if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add) and isinstance(value.left, ast.Name):
                    value = value.right
                if not isinstance(value, ast.Constant) or type(value.value) is not int or value.value < 0:
                    continue
                if lines is not None and value.lineno not in lines:
                    continue
                key = str(len(self.rows)+1) if short else f"{name}/{value.lineno}/{value.col_offset}"
                self.rows[key] = (name, value)
                labels[value.lineno] = key
            if len(files) > 1:
                plain.append("# " + name)
                parts.append("# " + name)
            for i,line in enumerate(raw, 1):
                if lines is None or i in lines:
                    plain.append(line)
                    parts.append(line + ("  #" + labels[i] if i in labels else ""))
        self.source = "\n".join(plain) + "\n"
        self.text = "\n".join(parts) + "\n"

    def literal_value(self, row):
        return self.rows[row][1].value

    def apply(self, command):
        if (type(command) is not dict or set(command) != {"row", "window", "old", "new"}
                or command["window"] != self.ticket or type(command["row"]) is not str
                or command["row"] not in self.rows or py_revision(self.files) != self.revision):
            raise ValueError("window or row mismatch")
        name, n = self.rows[command["row"]]
        old, new = command["old"], command["new"]
        if type(old) is not int or type(new) is not int or not 0 <= new <= 2**31-1 or old == new:
            raise ValueError("old or new integer mismatch")
        if old != n.value:
            raise LiteralMismatch("old or new integer mismatch")
        rows = self.files[name].encode().splitlines(keepends=True)
        line = rows[n.lineno-1]
        if line[n.col_offset:n.end_col_offset] != str(old).encode():
            raise ValueError("source mismatch")
        rows[n.lineno-1] = line[:n.col_offset] + str(new).encode() + line[n.end_col_offset:]
        files = {**self.files, name: b"".join(rows).decode()}
        ast.parse(files[name])
        return files


class Trial:
    def __init__(self, case, pkg, arm, whole=False):
        self.case, self.arm = case, arm
        doc = json.loads(pkg.read_bytes())
        entry = next(n["id"] for n in doc["nodes"] if n["kind"] == "function" and n["attributes"]["name"] == case.entry and "module" not in n["attributes"])
        if arm.startswith("omnis"):
            self.view = Window(pkg, None if whole else entry, arm.endswith("short"))
            nodes = {n["id"]: n for n in doc["nodes"]}
            parent = {child["id"]: n["id"] for n in nodes.values() for child in n["children"]}
            def eligible(uid):
                while uid in parent:
                    uid = parent[uid]
                a = nodes[uid]["attributes"]
                qualified = a.get("module", "") + "::" + a["name"] if a.get("module") else a["name"]
                return qualified == case.target
            matches = [key for key,(uid,old,_) in self.view.rows.items() if old == str(case.old) and eligible(uid)]
        else:
            self.view = PythonWindow(case.python, case.entry, arm.endswith("short"),whole)
            fname, _, target = case.target.rpartition("::")
            name = (fname or "main") + ".py"
            owner = next(n for n in ast.walk(ast.parse(case.python[name])) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name == target)
            matches = [key for key,(file,n) in self.view.rows.items() if file == name and n.value == case.old and owner.lineno <= n.lineno <= owner.end_lineno]
        if len(matches) != 1:
            raise ValueError((case.name, arm, matches))
        self.correct = {"window":self.view.ticket,"row":matches[0],"old":case.old,"new":case.new}

    def verify(self, command):
        candidate = self.view.apply(command)
        if command != self.correct:
            raise ValueError("requested edit was not made")
        if self.arm.startswith("omnis"):
            with tempfile.TemporaryDirectory() as folder:
                dest = Path(folder)/"new.ons"
                dest.write_bytes(candidate)
                output = native("run", dest, self.case.entry).strip()
                image = dest.with_suffix(".obc")
                native("build", dest, image)
                assert native("run", image, self.case.entry).strip() == output
            assert output == self.case.after
        else:
            output = run_py(candidate, self.case.entry)
            assert output == (self.case.py_after or self.case.after)
        return "verified"


RULE = ('Return exactly one JSON edit object with keys window (copy the supplied string), '
        'row (copy the string after # on the line to change), old and new (integers). '
        'Change only the requested literal. Use the given view.')
ARMS = ["python-location", "python-short", "omnis-uuid", "omnis-short"]
SELECTED_ARMS = [f"{address}-{reply}" for address in ("python-location","omnis-uuid")
                 for reply in ("full-reply","new-only")]


def messages(trial, selected=None):
    task = trial.case
    ask = task.task + " Entry: " + task.entry
    query = {"tool":"focus","entry":task.entry}
    answer = {"window":trial.view.ticket,"code":trial.view.text}
    if selected is not None:
        query.update(base=trial.view.revision, select=selected)
        answer["selected"] = selected
    # Agent receives the automatic retrieval log. All payloads and instructions are in the model input.
    return [{"role":"system","content":RULE},{"role":"user","content":ask+"\n"+wire(query)+"\n"+wire(answer)}]


