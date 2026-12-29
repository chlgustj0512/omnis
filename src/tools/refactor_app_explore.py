"""Read-only, file-aware projections of the compiler's checked application."""
from collections import Counter
from copy import deepcopy
import json

from refactor_app import SourceEdit, type_text
from refactor_explore import function_source
from refactor_inline import call_index
from refactor_intent import mentions
from refactor_ops import Edit, Refusal, children, descend, expressions_in, index, invariant, label, require
from refactor_scope import identity, library_exports


def location(row):
    data = dict(file=row["file"], line=row["line"], position=row["path"])
    uid = row["node"]["id"]
    if not uid.startswith("$"):
        data["id"] = uid
    return data


def source_text(project, rows, scope):
    """Use the compiler's physical statement starts, including continuations.
    Each file has its own numbering and physical order.
    """
    file = rows[scope[0]["id"]]["file"]
    app = project.linked_app
    path = app.paths[file]
    lines = project.snapshots[path].decode("utf-8-sig").split("\n")
    starts = sorted(r["line"]-1 for r in rows.values() if r["file"] == file)
    ends = dict(zip(starts, [*starts[1:], len(lines)], strict=True))
    invariant(len(ends) == len(starts) and 0 <= starts[0] <= starts[-1] < len(lines))
    parts = []
    for first in sorted(rows[n["id"]]["line"]-1 for n in scope):
        parts.append("\n".join(lines[first:ends[first]]).rstrip("\r\n"))
    return "\n".join(parts)


def library_names(project):
    return {uid: name for uid, _, _, name in library_exports(project)}


def signature(fn, rows, nodes, view):
    parts = list(children(nodes, fn))
    inputs = {p["attributes"]["name"]: type_text(p["attributes"]["type"], view["records"])
              for p in parts if p["kind"] == "input"}
    output, = [p["attributes"]["type"] for p in parts if p["kind"] == "output"]
    return dict(target=label(fn), **location(rows[fn["id"]]), inputs=list(inputs), inputTypes=inputs,
                output=type_text(output, view["records"]))


def describe(fn, rows, nodes, view, external, hits=None):
    data = signature(fn, rows, nodes, view)
    calls, bindings, evidence = {}, [], {}

    def note(name, role, uid, **extra):
        if hits and name in hits:
            at = rows[uid]["path"]
            evidence[name, role, at] = dict(name=name, role=role, position=at, **extra)

    note(label(fn), "function", fn["id"])
    note(fn["attributes"]["name"], "function", fn["id"])
    for node, exprs in expressions_in(nodes, fn):
        uid, a = node["id"], node["attributes"]
        if node["kind"] in ("const", "var", "input"):
            note(a["name"], node["kind"], uid)
            if node["kind"] != "input":
                bindings.append(a["name"])
        if node["kind"] == "set":
            note(nodes[a["target"]]["attributes"]["name"], "set", uid)
        for expr in exprs:
            if expr[0] == "call":
                key = expr[1]
                name = label(nodes[key]) if key in nodes else external.get(key)
                require(name, "E_IMPORT 호출의 실제 선언을 찾지 못했습니다.")
                calls[name] = None
                note(name, "call", uid)
                note(name.rpartition("::")[2], "call", uid)
            elif expr[0] == "field" and expr[2] in nodes:
                note(nodes[expr[2]]["attributes"]["name"], "readField", uid)
            # ["record", id] denotes a type, not a construction.
            elif len(expr) == 3 and expr[0] in ("record", "copy"):
                for member, value in expr[2]:
                    if member in nodes:
                        # A field may receive a previously computed local.
                        # Report that binding, never assume the whole return should move.
                        source = {}
                        if value[0] == "ref":
                            local = nodes[value[1]]
                            source = dict(binding=local["attributes"]["name"],
                                          declaration=rows[value[1]]["path"])
                        note(nodes[member]["attributes"]["name"], "writeField", uid, **source)
    data.update(calls=list(calls), bindings=bindings)
    if hits is not None:
        data["matches"] = list(evidence.values())
    return data


def listing(project, rows, doc, nodes, external):
    a = project.a
    hits = None
    if a.request:
        names = {n["attributes"]["name"] for n in nodes.values() if "name" in n["attributes"]}
        names.update(label(nodes[key]) for key in doc["roots"] if nodes[key]["kind"] == "function")
        for name in external.values():
            names.update((name, name.rpartition("::")[2]))
        hits = set(mentions(a.request, names))
    entries = []
    for uid in doc["roots"]:
        if nodes[uid]["kind"] != "function" or a.app_file and rows[uid]["file"] != a.app_file:
            continue
        entry = describe(nodes[uid], rows, nodes, project.linked_app.view, external, hits)
        if hits is None or entry["matches"]:
            entries.append(entry)
    # A name found in only one function is a better lead than a common
    # parameter. Keep all candidates, including ties, available for review.
    counts = Counter(name for row in entries for name in {m["name"] for m in row.get("matches", [])})

    def order(row):
        names = {m["name"] for m in row.get("matches", [])}
        return (min((counts[n] for n in names), default=0), -len(names),
                row["target"], row["file"], row["line"])

    entries.sort(key=order)
    page, size = a.page or 1, 20
    start = (page-1)*size
    require(not start or start < len(entries), "E_RANGE 요청한 목록 쪽이 없습니다.")
    result = dict(functions=entries[start:start+size], page=page, total=len(entries),
                  hasMore=start+size < len(entries))
    if hits is not None:
        result["matchedNames"] = sorted(counts)
        if not entries:
            result["question"] = "어떤 입력값이나 결과 항목을 다루나요? 일치하는 이름을 찾지 못했습니다."
        elif len(entries) > 1:
            result["question"] = "일치하는 함수가 여러 개입니다. 소속·파일과 읽거나 만드는 값을 확인하세요."
    return result


def choices(fn, rows, scope, effects, *, files=None, records=(), limit=40, instance=False):
    """Try the actual extraction rule on just the selected tree. No generated
    source, file writes or fabricated stable IDs leave this query."""
    options, omitted = [], {}
    facts = rows if files else {n["id"]: rows[n["id"]]["type"] for n in scope}
    candidates = [n for n in scope if n["kind"] in ("return", "const", "var")]
    for node in candidates[:limit]:
        uid = node["id"]
        selector = uid
        if uid.startswith("$"):
            selector = "@return" if node["kind"] == "return" else node["attributes"]["name"]
        # Do not promote a position to a selector when several returns or
        # shadowed declarations would cause the real editor to refuse.
        try:
            require(not effects, "E_EFFECT")
            # Package inference resolves nominal types through record declarations.
            doc = dict(nodes=deepcopy(scope) + list(records), roots=[fn["id"]], packageId=None)
            owner = doc["nodes"][0]
            trial = SourceEdit(doc, owner, rows, files) if files else Edit(doc, owner)
            info = trial.extract(selector, "검토용_" + fn["attributes"]["name"], facts)
            require(info["site"] == uid, "E_AMBIGUOUS")
            if instance:
                origins, _ = trial.lift_types(uid)
                require(all("typeRange" in rows[key] for key in origins.values()), "E_TYPE")
        except Refusal as error:
            reason = str(error).split()[0]
            omitted[reason] = omitted.get(reason, 0)+1
            continue
        options.append(dict(selector=selector, kind=node["kind"], captured=info["captured"],
                            **location(rows[uid])))
    return dict(choices=options, omitted=omitted, truncated=len(candidates)>limit)


def callers(rows, doc, nodes, uid):
    sites, _ = call_index(doc, nodes, uid)
    return [dict(caller=label(nodes[owner]), calls=count, **location(rows[site]))
            for owner, uses in sites.items() for site, count in uses.items()]


def package_detail(project, app_rows, app_doc, app_nodes):
    file, doc, path, fn = project.subject()
    uid = fn["id"]
    nodes = index(doc)
    positions = json.loads(project.run("locate", path, "--type"))["statements"]
    rows = {r["id"]: dict(r, file=file, node=nodes[r["id"]]) for r in positions}
    records = [nodes[k] for k in doc["roots"] if nodes[k]["kind"] == "record"]
    # Show the aliases accepted by the editor even on a second hop to a
    # package helper. Inference and trial edits still use the original tree.
    aliases = {link["module"]: alias for alias, link in project.imports.items()
               if identity(link) == identity(doc)}
    display = nodes.copy()
    for key in doc["roots"]:
        attrs = nodes[key]["attributes"]
        if attrs.get("module") in aliases:
            display[key] = dict(nodes[key], attributes=dict(attrs, module=aliases[attrs["module"]]))
    view = dict(records={r["id"]: label(display[r["id"]]) for r in records})
    data = describe(display[uid], rows, display, view, {})
    data.update(packageId=doc["packageId"],
                revision=doc["revision"], source=function_source(project, file, rows[uid]["path"]),
                effects=project.effects(path, uid))
    if project.a.callers:
        data["incoming"] = callers(app_rows, app_doc, app_nodes, uid) + callers(rows, doc, display, uid)
    if project.a.choices:
        data.update(choices(fn, rows, list(descend(nodes, fn)), data["effects"], records=records))
    return data


def detail(project, rows, doc, nodes, external):
    app, a = project.linked_app, project.a
    fn = app.select(a, rows, doc)
    scope = list(descend(nodes, fn))
    data = describe(fn, rows, nodes, app.view, external)
    data.update(source=source_text(project, rows, scope), effects=app.view["effects"][fn["id"]])
    if a.callers:
        data["incoming"] = callers(rows, doc, nodes, fn["id"])
    if data["file"] in app.bindings:
        data["instances"] = []
        for other in app.instances(rows, fn):
            entry = signature(other, rows, nodes, app.view)
            entry["bindings"] = app.bindings[entry["file"]]
            if a.callers:
                entry["incoming"] = callers(rows, doc, nodes, other["id"])
                for site in entry["incoming"]:
                    site["sourcePath"] = app.paths[site["file"]]
            data["instances"].append(entry)
    if a.choices:
        data.update(choices(fn, rows, scope, data["effects"], files=app.labels,
                            instance=data["file"] in app.bindings))
    return data


def explore_app(project):
    app, a = project.linked_app, project.a
    listed = project.input_list
    args = project.library_args(project.base, project.lock)
    source, options = app.command_inputs(project, project.base, args)
    app.inspect(project, project.base, [*source, *options])
    rows, doc = app.document()
    if app.package_alias(project):
        data = package_detail(project, rows, doc, index(doc))
    else:
        lookup = detail if a.target else listing
        data = lookup(project, rows, doc, index(doc), library_names(project))
    if listed:
        # Keep the short file selector accepted by --app-file. The relative
        # path tells a reader where to open it, without leaking a temp root.
        for row in [*data.get("functions", [data]), *data.get("incoming", []), *data.get("choices", [])]:
            row["sourcePath"] = app.paths.get(row["file"], row["file"])
            if row["file"] in app.bindings:
                row["bindings"] = app.bindings[row["file"]]
        if app.key:
            data["inputKey"] = app.key
    project.freshness()
    if a.json:
        report = dict(operation="explore", seen=project.seen, compilerCalls=project.commands,
                      executed=False, **data)
        print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
        return
    roles = dict(function="함수", var="변수", const="상수", input="입력", set="대입", call="호출",
                 readField="칸 읽기", writeField="칸 채우기")
    for row in data.get("functions", [data]):
        params = ", ".join(f"{name} {kind}" for name, kind in row["inputTypes"].items())
        print(f'{row["target"]}({params}) → {row["output"]}  ·  {row.get("sourcePath", row["file"])}:{row["line"]} [{row["position"]}]')
        if row["calls"]:
            print("  직접 호출  " + ", ".join(row["calls"]))
        for match in row.get("matches", []):
            binding = f' ← {match["binding"]} [{match["declaration"]}]' if "binding" in match else ""
            print(f'  [{match["position"]}] {roles[match["role"]]} {match["name"]}{binding}')
    for entry in data.get("instances", []):
        print(f'  같은 원문  {entry["target"]} · {entry["file"]} · {entry["bindings"]}')
        if entry["file"] != data["file"]:
            for site in entry.get("incoming", []):
                print(f'    호출자  {site["caller"]}  {site["file"]}:{site["line"]} [{site["position"]}]')
    if data.get("question"):
        print(data["question"])
    if data.get("hasMore"):
        print(f'전체 {data["total"]}개 중 다음 쪽  --page {data["page"]+1}')
    if "source" in data:
        print(data["source"])
        for effect in data["effects"]:
            print(f'  외부 작용  {effect["operation"]} · {effect["context"]}')
    for call in data.get("incoming", []):
        print(f'  호출자  {call["caller"]}  {call.get("sourcePath", call["file"])}:{call["line"]} [{call["position"]}] · {call["calls"]}회')
    if "choices" in data:
        print("식 분리 후보 · 실제 이름과 실행 결과는 extract에서 검사합니다.")
        if listed and (alias := app.package_alias(project)):
            print(f"  --edit-library {alias} 옵션으로 이 패키지와 잠금의 사본을 함께 갱신합니다.")
        for choice in data["choices"]:
            print(f'  [{choice["position"]}] {choice["selector"]} · 입력 {", ".join(choice["captured"]) or "없음"}')
        for code, count in data["omitted"].items():
            print(f"  제외  {code} {count}건")
        if data["truncated"]:
            print("처음 40개 식만 분석했습니다.")
    if listed and app.key:
        print("제작 입력 키  " + app.key)
    print("조회 지문  " + project.seen)
