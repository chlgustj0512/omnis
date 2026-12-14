"""Python control for the straight-line local declarations in the reward fixtures."""
import ast
import hashlib
import subprocess
import sys

from benchmark import measure
from compare import wire


def source_for(size):
    program = [
        "def 기록보상(점수: int) -> Fraction:\n    return Fraction(점수)\n",
        "def 보상(기록: int | None) -> Fraction:\n    if 기록 is not None:\n"
        "        return 기록보상(기록)\n    점수: Fraction = Fraction(1, 2)\n    return 점수\n"
    ]
    offset = (size - 2) // 2
    functions = []
    for n in range(1, size + 1):
        if offset + 1 <= n <= offset + 2:
            functions.append(program[n - offset - 1])
        elif n % 3 == 0:
            functions.append(f"def 연습{n}(점수: int) -> int:\n    return 점수\n")
        else:
            functions.append(f"def 연습{n}() -> int:\n    return {n}\n")
    return "from fractions import Fraction\n\n" + "\n".join(functions)


def address(node):
    return f"{node.lineno}:{node.col_offset}"


def byte_span(node, name, lines, offsets):
    begin = offsets[node.lineno - 1] + node.col_offset
    assert lines[node.lineno - 1][node.col_offset:].startswith(name.encode())
    return begin, begin + len(name.encode())


def analyze(data, statement=None):
    source = data.decode()
    root = ast.parse(source)
    lines = data.splitlines(keepends=True)
    offsets, consumed = [], 0
    for line in lines:
        offsets.append(consumed)
        consumed += len(line)
    uses, spans = [], {}
    for fn in (n for n in root.body if isinstance(n, ast.FunctionDef)):
        declarations = {a.arg: (a, a.annotation) for a in fn.args.args}
        for n in ast.walk(fn):
            if isinstance(n, ast.AnnAssign):
                assert isinstance(n.target, ast.Name) and n.target.id not in declarations
                declarations[n.target.id] = n.target, n.annotation
        parent = {child: n for n in ast.walk(fn) for child in ast.iter_child_nodes(n)}
        for name, (node, _) in declarations.items():
            spans[address(node)] = [byte_span(node, name, lines, offsets)]
        for n in ast.walk(fn):
            if not isinstance(n, ast.Name) or not isinstance(n.ctx, ast.Load) or n.id not in declarations:
                continue
            node, annotation = declarations[n.id]
            owner = parent[n]
            while not isinstance(owner, ast.stmt):
                owner = parent[owner]
            if statement is None or address(owner) == statement:
                uses.append({"statement": address(owner), "role": "read", "id": address(node),
                             "name": n.id, "type": ast.unparse(annotation)})
            spans[address(node)].append(byte_span(n, n.id, lines, offsets))
    return {"revision": hashlib.sha256(data).hexdigest(), "uses": uses}, spans


def apply(source, patch, output):
    data = source.read_bytes()
    report, spans = analyze(data)
    if report["revision"] != patch["base"] or patch["id"] not in spans:
        raise ValueError("base or declaration changed")
    for begin, end in sorted(spans[patch["id"]], reverse=True):
        data = data[:begin] + patch["value"].encode() + data[end:]
    ast.parse(data)
    output.write_bytes(data)


def fixture(folder, size, new_name, count):
    folder.mkdir()
    path = folder / "base.py"
    source = source_for(size)
    data = source.encode()
    path.write_bytes(data)
    target = source.index("    점수: Fraction")
    statement = f"{source[:target].count(chr(10)) + 2}:4"
    reference = source[:target] + source[target:].replace("    점수: Fraction", f"    {new_name}: Fraction", 1).replace(
        "    return 점수\n", f"    return {new_name}\n", 1)
    oracle = folder / "reference.py"
    oracle.write_bytes(reference.encode())
    for program in (source, reference):
        proc = subprocess.run([sys.executable, "-I", "-c",
                               program + "\nprint(보상(0), 보상(7), 보상(None))"],
                              capture_output=True, timeout=20, encoding="utf8")
        assert proc.returncode == 0 and proc.stdout.strip() == "0 7 1/2", proc.stderr
    views, metrics = {}, {}
    for arm, selection in (("full", None), ("selected", statement)):
        views[arm], metrics[arm] = measure(lambda: analyze(path.read_bytes(), selection)[0])
    assert views["selected"] == {**views["full"], "uses": [
        u for u in views["full"]["uses"] if u["statement"] == statement]}
    use, = views["selected"]["uses"]
    direct = folder / "direct.py"
    apply(path, {"base": views["selected"]["revision"], "id": use["id"], "value": new_name}, direct)
    assert direct.read_bytes() == oracle.read_bytes()
    controls = {"functions": size, "uses": len(views["full"]["uses"]), "sourceTokens": count(source),
                "viewTokens": {a: count(wire(v)) for a, v in views.items()}, "lookupCosts": metrics,
                "oracleSha256": hashlib.sha256(reference.encode()).hexdigest(), "directModelCalls": 0}
    return path, oracle, views, statement, controls
