"""Read-only views of the same checked ONS identities and ranges used by block."""
from copy import deepcopy
import json

from refactor_ops import Refusal, children, descend, expressions, index, label, require, unused_inputs
from refactor_block import Flow, HEADS, STATEMENTS
from refactor_scope import identity
from refactor_inline import call_index
import refactor_value


def function_root(project, file, fn, rows):
    # Packing source without explicit IDs can reorder roots. Only ever return
    # a path we can map back to the user's original document.
    if file.endswith(".ons"):
        return next(r["path"] for r in rows if r["id"] == fn["id"])
    if file not in project.declarations:
        project.declarations[file] = json.loads(project.run("locate", project.base/file, "--declaration"))["statements"]
    decl = project.declarations[file]
    names = [r["path"] for r in decl if r["kind"] == "function"
             and r["declared"]["value"] == fn["attributes"]["name"]]
    pinned = [r["path"] for r in decl if r.get("id") == fn["id"]]
    return pinned[0] if pinned else names[0] if len(names) == 1 else None


def expressions_in(nodes, n):
    for row in descend(nodes, n):
        items = []
        def visit(e):
            items.append(e)
            return e
        expressions(deepcopy(row), visit)
        yield row, items


def overview(project, *, existing=None, helper=None, offer=None):
    # List only the modules for which the editor accepts a target. Do not
    # present unlinked modules from the same package as editable app aliases.
    visible = {}
    for alias, link in project.imports.items():
        file = project.libs[identity(link)]
        visible.setdefault(file, {}).setdefault(link["module"], []).append(alias)
    result = []
    sources = []
    for file, modules in (visible or {project.app: {}}).items():
        doc, path = existing[1:] if existing and existing[0] == file else project.read(file)
        nodes = index(doc)

        def targets(fn):
            attrs = fn["attributes"]
            if not modules:
                return [label(fn)]
            return [a + "::" + attrs["name"] for a in sorted(modules.get(attrs.get("module"), []))]

        for uid in doc["roots"]:
            fn = nodes[uid]
            if fn["kind"] != "function" or not targets(fn):
                continue
            inputs, locals_, calls = [], [], {}
            for n, items in expressions_in(nodes, fn):
                if n["kind"] == "input":
                    inputs.append(n["attributes"]["name"])
                elif n["kind"] in ("const", "var"):
                    locals_.append(n["attributes"]["name"])
                for e in items:
                    if e[0] == "call":
                        called = nodes[e[1]]
                        if targets(called):
                            for name in targets(called):
                                calls[name] = None
            for target in targets(fn):
                result.append(dict(target=target, inputs=inputs, bindings=locals_,
                                   calls=list(calls), file=file))
                if helper:
                    sources.append((doc, nodes, fn, path))
    if helper:
        from refactor_intent import resolve
        intent = resolve(project, result, sources, helper, offer=offer)
    result.sort(key=lambda row: (row["target"], row["file"]))
    return (result, intent) if helper else result


def candidates(nodes, fn, root):
    """Contiguous producers of a value, plus whole control statements.

    Stop at unrelated siblings. Never jump across an instruction, even if
    observable dependencies beyond this simple analysis might allow it.
    """
    def walk(parent, path):
        group = [(nodes[edge["id"]], path + "-" + edge["positionKey"])
                 for edge in parent["children"]]
        if parent["kind"] in HEADS:
            siblings = [(n, key) for n, key in group if n["kind"] in STATEMENTS]
            providers = []
            for j, (n, key) in enumerate(siblings):
                needs, sends = set(), set()
                if n["kind"] in ("var", "const"):
                    sends.add(n["id"])
                for row, items in expressions_in(nodes, n):
                    needs.update(e[1] for e in items if e[0] == "ref")
                    if row["kind"] == "set":
                        sends.add(row["attributes"]["target"])
                if n["kind"] in ("if", "loop", "match"):
                    yield key
                    if j+2 == len(siblings) and siblings[-1][0]["kind"] == "return":
                        yield key + ".." + siblings[-1][1]
                # Carry modified outer variables across earlier writes, even
                # when the last write does not itself read the old value.
                required = needs | sends
                for start in range(j-1, -1, -1):
                    reads, writes = providers[start]
                    if not required.intersection(writes):
                        break
                    required.update(reads | writes)
                    yield siblings[start][1] + ".." + key
                providers.append((needs, sends))
        for n, key in group:
            if n["children"]:
                yield from walk(n, key)
    yield from walk(fn, root)


def options(nodes, fn, root, facts, limit=40):
    seen, rows = set(), []
    rejected = {}
    for span in candidates(nodes, fn, root):
        if span in seen:
            continue
        if len(seen) == limit:
            return dict(choices=rows, omitted=rejected, truncated=True)
        seen.add(span)
        try:
            flow = Flow(nodes, fn, span, facts, root)
        except Refusal as exc:
            reason = str(exc).split()[0]
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        rows.append(dict(span=span, **flow.summary()))
    return dict(choices=rows, omitted=rejected, truncated=False)


def groups(nodes, parent, path):
    """Canonical sibling addresses for validating any manual span in a read session."""
    if parent["kind"] in HEADS:
        group = [path + "-" + e["positionKey"] for e in parent["children"]
                 if nodes[e["id"]]["kind"] in STATEMENTS]
        if group:
            yield group
    for edge in parent["children"]:
        child = nodes[edge["id"]]
        if child["children"]:
            yield from groups(nodes, child, path + "-" + edge["positionKey"])


def incoming(project, file, doc, fn, rows):
    nodes = index(doc)
    sites, _ = call_index(doc, nodes, fn["id"])
    for owner, uses in sites.items():
        other = nodes[owner]
        name = label(other) if other["attributes"].get("module") != fn["attributes"].get("module") else other["attributes"]["name"]
        root = function_root(project, file, other, rows)

        def walk(node, path):
            if node["id"] in uses:
                yield dict(caller=name, position=path, calls=uses[node["id"]])
            for edge in node["children"]:
                child_path = path + "-" + edge["positionKey"] if path else None
                yield from walk(nodes[edge["id"]], child_path)
        yield from walk(other, root)


def function_source(project, file, root):
    # Render the original numbering, including nested jump destinations.
    lines = project.run("show", project.base/file, "--lang", "ko", "--compact").decode("utf8").splitlines()
    selected = [line for line in lines if line.partition(" ")[0].partition("-")[0] == root]
    require(selected, "E_SOURCE 선택한 함수의 원문을 확인할 수 없습니다.")
    return "\n".join(selected)


def detail(project):
    file, doc, path, fn = project.subject()
    rows = json.loads(project.run("locate", path, "--type"))["statements"]
    root = function_root(project, file, fn, rows)
    require(root, "E_RANGE 동명 함수의 원문 번호를 구별할 수 없습니다. 고정 ID가 있는 패키지를 사용하세요.")
    result = dict(target=project.a.target, file=file, source=function_source(project, file, root))
    if getattr(project.a, "callers", False):
        result["incoming"] = list(incoming(project, file, doc, fn, rows))
    if project.a.choices:
        project.pure(path, fn["id"])
        facts = {r["id"]: r["type"] for r in rows}
        nodes = index(doc)
        result.update(options(nodes, fn, root, facts), unusedInputs=unused_inputs(nodes, fn))
        result["groups"] = list(groups(nodes, fn, root))
    return result


def explore(project):
    project.build(project.base, project.work/"review.obc", project.app, project.lock)
    if getattr(project.a, "member", None):
        file, doc, path, owner = project.subject(value=True)
        _, _, info = refactor_value.analyze(project, path, doc, owner, project.a.member)
        view = dict(file=file, member=info)
    elif getattr(project.a, "request", None):
        from refactor_assist import requested_name
        helper = requested_name(project.a.request, project.a.new_name)
        catalog, intent = overview(project, helper=helper)
        intent["spans"] = list(intent.get("spans", {}))
        view = dict(functions=catalog, intent=intent)
    else:
        view = detail(project) if project.a.target else dict(functions=overview(project))
    project.freshness()
    report = dict(operation="explore", seen=project.seen, compilerCalls=project.commands, **view)
    if project.a.json:
        print(json.dumps(report, ensure_ascii=False))
        return
    for fn in view.get("functions", []):
        print(f'{fn["target"]}({", ".join(fn["inputs"])})  ·  {fn["file"]}')
        if fn["bindings"]:
            print("  내부 값  " + ", ".join(fn["bindings"]))
        if fn["calls"]:
            print("  직접 호출  " + ", ".join(fn["calls"]))
    if "source" in view:
        print(view["source"])
    if "member" in view:
        refactor_value.describe(view["member"])
    if "incoming" in view:
        print(f'같은 패키지에서 이 함수를 부르는 문장 {len(view["incoming"])}개 · 합치기 가능 여부는 별도 검사')
        for row in view["incoming"]:
            place = row["position"] or "위치 미확인"
            print(f'  {row["caller"]}  {place}  ·  호출 {row["calls"]}곳')
    if "choices" in view:
        if view["unusedInputs"]:
            print("본문에서 쓰지 않는 입력  " + ", ".join(view["unusedInputs"]) + "  ·  signature --drop으로 검토할 수 있습니다.")
        print("\n분리 후보 · 데이터 흐름 분석만 수행했습니다. 다른 구간도 직접 지정할 수 있습니다.")
        for row in view["choices"]:
            suffix = []
            if row["returns"]:
                suffix.append("뒤로 진행하지 않음" if row["terminal"] else "중간 반환")
            if row["propagates"]:
                suffix.append("실패 전파")
            print(f'{row["span"]}  입력 {", ".join(row["captured"]) or "없음"}  →  '
                  f'이어 쓸 값 {", ".join(row["outputs"]) or "없음"}' +
                  ("  ·  " + ", ".join(suffix) if suffix else ""))
        if view["omitted"]:
            print("제외한 구간  " + ", ".join(f"{k} {v}개" for k, v in view["omitted"].items()))
        if view["truncated"]:
            print("처음 40개 구간만 분석했습니다.")
    if "intent" in view:
        plan = view["intent"]
        if "question" in plan:
            print("확인 필요  " + plan["question"])
        else:
            print(f'요청과 일치하는 구간  {plan["target"]}  {", ".join(plan["spans"])} → {plan["name"]}')
            print("구조와 실행 검사는 block에서 진행합니다.")
    print("조회 지문  " + project.seen)
