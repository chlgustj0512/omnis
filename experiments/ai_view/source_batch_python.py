"""Python AST control for the same preselected call, declaration and return expression."""
import ast
from hashlib import sha256


def positions(source, node):
    starts = [0]
    starts.extend(i + 1 for i, value in enumerate(source) if value == 10)
    return starts[node.lineno - 1] + node.col_offset, starts[node.end_lineno - 1] + node.end_col_offset


def structure(source):
    tree = ast.parse(source)
    main, function = tree.body[:2]
    caller, result = main.body[0], function.body[0]
    assert isinstance(caller, ast.Return) and isinstance(result, ast.Return)
    return {"1":main,"1-2":caller,"2":function,"2-4":result}


def selection(path, labels):
    source = path.read_bytes()
    stamp = sha256(source).hexdigest()
    nodes = structure(source)
    statements = []
    for label in labels:
        node = nodes[label]
        start, end = positions(source, node)
        if isinstance(node, ast.FunctionDef):
            end = source.index(b"\n", start)
        parent = label.split("-")[0]
        parent_ref = {"kind":"none"} if parent == label else {
            "kind":"statement","path":parent,"numberAt":positions(source, nodes[parent])[0]}
        statements.append({"path":label,"status":"found","line":node.lineno,"byteRange":[start,end],
                           "text":source[start:end].decode(),"parent":parent_ref})
    if len(labels) == 1:
        return {"sourceSha256":stamp, **statements[0]}
    return {"sourceSha256":stamp,"status":"batch","statements":statements}


def execute(source):
    env = {}
    exec(compile(source, "<source-batch-control>", "exec"), env)
    return env["주함수"]()


def fixtures(folder, cases, modes, labels):
    views = {mode:{} for mode in modes}
    events, bases = {}, {}
    for key, (fillers, expression, target, expected) in cases.items():
        path = folder / f"{key}.py"
        source = ("def 주함수() -> int:\n    return (\n        더하기(left=20,right=22)\n    )\n\n"
                  f"def 더하기(left:int,right:int) -> int:\n    return {expression}\n")
        for number in range(3, 3 + fillers):
            source += f"\ndef 보조{number}() -> int:\n    return {number}\n"
        raw = source.encode()
        path.write_bytes(raw)
        tree = ast.parse(raw)
        assert len(tree.body) == 2 + fillers and execute(raw) != target
        call = structure(raw)["1-2"].value
        right, = [kw.value for kw in call.keywords if kw.arg == "right"]
        begin, end = positions(raw, right)
        assert raw[begin:end] == b"22"
        stamp = sha256(raw).hexdigest()
        bases[key] = path, raw, stamp, begin, end
        for mode in modes:
            records = []
            for group in ([[label] for label in labels] if mode == "separate" else [labels]):
                query = {"tool":"source_statement","file":path.name}
                query["path" if len(group) == 1 else "paths"] = group[0] if len(group) == 1 else group
                records.append({"request":query, "response":selection(path,group)})
            replies = [row["response"] for row in records]
            views[mode][key] = {"review":stamp,"responses":replies}
            events[mode,key] = records
        separate = views["separate"][key]["responses"]
        batch, = views["batch"][key]["responses"]
        assert separate == [{"sourceSha256":stamp, **r} for r in batch["statements"]]

    def verify(mode, answer, key):
        if type(answer) is not dict or set(answer) != {"new"} or type(answer["new"]) is not int:
            raise ValueError("Return one integer in new.")
        right = answer["new"]
        if not -1_000_000 <= right <= 1_000_000:
            raise ValueError("The selected small integer edit is out of range.")
        path, raw, stamp, begin, end = bases[key]
        assert sha256(path.read_bytes()).hexdigest() == stamp
        candidate = raw[:begin] + str(right).encode("ascii") + raw[end:]
        actual = execute(candidate)
        if actual != cases[key][2]:
            raise ValueError(f"Candidate output {actual} differs from the requested output. Check the selected expression.")
        assert right == cases[key][3] and path.read_bytes() == raw
        return {"verified":True,"output":actual,"changedPaths":["1-2"],"revision":sha256(candidate).hexdigest()}

    for key, (_, _, target, expected) in cases.items():
        assert verify("batch", {"new":expected}, key)["output"] == target
    return views, verify, events
