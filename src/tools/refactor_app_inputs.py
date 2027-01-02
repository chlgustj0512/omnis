"""Render the shared signature transforms into the original linked app files."""
from bisect import bisect_right
from copy import deepcopy
from hashlib import sha256
import json
import re

from refactor_app import SourceEdit, declared_type, type_text
from refactor_inputs import TaskChecks, checked_entry, check_permutation, protect_entry, scope
from refactor_ops import children, descend, expressions, index, invariant, label, require, serialize
from refactor_share import quote


def policy(project, directory, fn, params):
    app = project.linked_app
    source, options = app.command_inputs(project, directory, project.library_args(directory, project.lock))
    if app.manifest and app.manifest[0]:
        options.extend(["--expect-inputs", app.manifest[0]])
    key = [label(fn)] if fn["id"].startswith("$") else ["--id", fn["id"]]
    row = json.loads(project.run("entry-contract", *source, *key, *options, "--json"))
    if app.manifest:
        require((row.get("inputKey"), row.get("sources")) == app.manifest,
                "E_STALE 실행 입구와 편집 대상 앱의 원문·모듈 또는 판본이 다릅니다.")
    return checked_entry(row, fn, params)


def pin(uid):
    return "" if uid.startswith("$") else f'@"{uid}"'


class Source:
    """Ranges from the parser address UTF-8 bytes without a BOM."""
    def __init__(self, path, rows):
        raw = path.read_bytes()
        self.raw = raw.removeprefix(b"\xef\xbb\xbf")
        self.bom = raw[:len(raw)-len(self.raw)]
        self.nl = b"\r\n" if b"\r\n" in raw else b"\n"
        self.starts = [0, *(m.end() for m in re.finditer(b"\n", self.raw))]
        self.lines = sorted(r["line"] for r in rows)
        self.edits = []

    def number(self, row):
        start = self.starts[row["line"]-1]
        while self.raw[start:start+1] in (b" ", b"\t"):
            start += 1
        end = start+len(row["path"])
        require(self.raw[start:end] == row["path"].encode(), "E_RANGE 문장 번호 위치가 다릅니다.")
        return start, end

    def declaration(self, row):
        _, start = self.number(row)
        nxt = bisect_right(self.lines, row["line"])
        end = self.starts[self.lines[nxt]-1] if nxt < len(self.lines) else len(self.raw)
        # Keep blank lines and the final line ending at the destination.
        return start, start+len(self.raw[start:end].rstrip(b" \t\r\n"))

    def replace(self, start, end, text):
        self.edits.append((start, end, text.encode() if isinstance(text, str) else text))

    def render(self):
        out, cursor = [self.bom], 0
        for start, end, data in sorted(self.edits):
            require(cursor <= start <= end <= len(self.raw), "E_RANGE 편집할 입력의 범위가 겹치거나 잘못됐습니다.")
            out.extend((self.raw[cursor:start], data))
            cursor = end
        return b"".join([*out, self.raw[cursor:]])


def planned_calls(node, old, new):
    # Traverse in source order, just like the compiler's inputSites. A
    # forwarded call still reaches the old entry (e.g. a discarded failure).
    def visit(value):
        if isinstance(value, list):
            if len(value) == 3 and value[0] == "call" and value[1] in (old, new):
                yield value[1] == new
            for part in value:
                yield from visit(part)

    for value in node["attributes"].values():
        yield from visit(value)


def dropped_spans(args, bindings):
    """Remove contiguous runs including one separator, never a retained value."""
    i = 0
    while i < len(args):
        if args[i][-1] in bindings:
            i += 1
            continue
        first = i
        while i < len(args) and args[i][-1] not in bindings:
            i += 1
        if i < len(args):
            yield args[first][0], args[i][0]
        else:
            yield args[first-1][1] if first else args[0][0], args[-1][1]


def rewrite_calls(source, row, plan, old, helper, bindings, *, local=False):
    uid = helper["id"]
    name = quote(helper["attributes"]["name"])
    prefix = quote(helper["attributes"]["module"]) + "::" if "module" in helper["attributes"] else ""
    sites = row.get("inputSites", [])
    calls = [s for s in sites if s.get("function") == old]
    moves = list(planned_calls(plan, old, uid))
    require(len(calls) == len(moves), "E_SCOPE 원문 호출과 계획한 호출의 수가 다릅니다.")
    deleted = []
    for site, move in zip(calls, moves):
        if not move:
            continue
        require(not site.get("functionSlot"), "E_SCOPE 함수 빈칸을 특정 도우미 호출로 바꿀 수 없습니다.")
        start, end, first, last = site["name"]
        source.replace(start, end, name if local and not site.get("qualified") else prefix + name)
        if first:
            source.replace(first, last, pin(uid))
        args = site["arguments"]
        for left, right in dropped_spans(args, bindings):
            # Preserve line numbers inside a multiline argument list.
            deleted.append((left, right))
            source.replace(left, right, b"".join(re.findall(rb"\r?\n[ \t]*", source.raw[left:right])))
        for _, _, first, last, arg in args:
            if first and arg in bindings:
                source.replace(first, last, pin(bindings[arg]))
    for site in sites:
        if site.get("input") in bindings:
            first, last = site["read"]
            if not any(a <= first < b for a, b in deleted):
                source.replace(first, last, pin(bindings[site["input"]]))


def rekey(node, ids):
    """Remap only declaration references, never text equal to a temporary key."""
    node = deepcopy(node)
    node["id"] = ids[node["id"]]
    for edge in node["children"]:
        edge["id"] = ids[edge["id"]]
    if node["kind"] in ("set", "break", "continue"):
        a = node["attributes"]
        a["target"] = ids[a["target"]]

    def visit(expr):
        if expr[0] == "ref":
            expr[1] = ids[expr[1]]
        elif expr[0] == "call" and expr[1] in ids:
            expr[1] = ids[expr[1]]
            for pair in expr[2]:
                pair[0] = ids[pair[0]]
        return expr

    expressions(node, visit)
    return node


class LinkedInputs:
    def __init__(self, project):
        self.app = project.linked_app
        require(not self.app.package_alias(project),
                "E_SCOPE 패키지 입력 변경은 앱 원문 편집과 분리해 패키지 별명으로 요청하세요.")
        self.rows, self.doc = self.app.document()
        self.old = index(self.doc)
        fn = self.app.edit_target(project.a, self.rows, self.doc)
        self.uid = fn["id"]
        self.targets = self.app.instances(self.rows, fn)
        self.direct = project.a.action == "reorder"
        self.sources = {}
        self.by_file = {file: [] for file in self.app.labels}
        self.numbers = {file: i for i, file in enumerate(self.app.labels)}
        for row in self.rows.values():
            self.by_file[row["file"]].append(row)
        self.effects = self.app.view["effects"].copy()

    def apply(self, project):
        a = project.a
        doc = deepcopy(self.doc)

        def source(file):
            if file not in self.sources:
                self.sources[file] = Source(project.base/self.app.paths[file], self.by_file[file])
            return self.sources[file]

        checks = TaskChecks(project, self.uid)
        project.task_checks = checks
        self.plans = []
        additions = {}
        for fn in self.targets:
            uid = fn["id"]
            params = [n for n in children(self.old, fn) if n["kind"] == "input"]
            entry = policy(project, project.base, fn, params)
            edit = SourceEdit(doc, index(doc)[uid], self.rows, self.app.labels)
            if self.direct:
                protect_entry(entry)
                info = edit.reorder(a.order)
                names = [p["attributes"]["name"] for p in params]
                order = check_permutation(deepcopy(self.doc), uid, names, a.order, edit, info)
                primary = source(edit.file)
                spans = [primary.declaration(self.rows[n["id"]]) for n in params]
                for i, j in enumerate(order):
                    if i != j:
                        start, end = spans[j]
                        primary.replace(*spans[i], primary.raw[start:end])
                checks.layout = order
            else:
                info = edit.signature(a.item, a.order, a.drop)
                helper = edit.nodes[info["helperId"]]
                scope(info["functionId"] == uid and info["helperId"] in edit.new and
                      helper["attributes"]["name"] == a.item and info["helper"] == label(helper))
                inputs = {p["attributes"]["name"]: p["attributes"] for p in params}
                scope(info["inputs"] == list(inputs))
                scope(info["dropped"] == (a.drop or []) and
                      info["order"] == (a.order or [n for n in info["inputs"] if n not in info["dropped"]]))
                scope([n["attributes"] for n in children(edit.nodes, helper) if n["kind"] == "input"]
                      == [inputs[name] for name in info["order"]])
                scope(sha256(serialize(doc)).hexdigest() == edit.input_digest)
                info["canReorder"] = not info["dropped"] and not entry["protectPosition"]
                additions[helper["id"]] = edit.file, edit.number
                self.effects[helper["id"]] = self.effects[uid]
            # Task histories track a single forwarded entry. Never treat an
            # observation of one specialization as evidence for another.
            if len(self.targets) > 1:
                require(not info["launchSites"] and not self.effects[uid],
                        "E_EFFECT 여러 모듈의 작업 시작 또는 외부 작용을 함께 옮길 수 없습니다.")
            if uid == self.uid:
                checks.bind(info)
            for caller in dict.fromkeys([uid, *info["callerIds"], *info["launchCallerIds"]]):
                if caller in self.old:
                    checks.observe_effects(project, caller, self.old, self.effects[caller])
                else:
                    scope(caller in additions and not self.effects[caller])
            require(not info["launchSites"] or checks.effects, "E_EFFECT 작업을 시작하는 호출자를 확인하지 못했습니다.")
            info.update(appFile=edit.file, entryContract=entry, preservedIds=sum(
                not k.startswith("$") for k in self.rows), addedIds=sum(not k.startswith("$") for k in edit.new))
            sites = info["namedSites"] if self.direct else info["sites"]
            info["locations"] = [dict(file=self.rows[k]["file"], path=self.rows[k]["path"],
                                      line=self.rows[k]["line"]) for k in sites]
            if project.input_list:
                info["sourcePath"] = self.app.paths[edit.file]
                for site in info["locations"]:
                    site["sourcePath"] = self.app.paths[site["file"]]
            annotation = "" if self.direct else edit.module_annotation(
                helper["attributes"], self.app.modules.get(edit.file))
            self.plans.append((annotation, params, info))

        self.nodes = index(doc)
        self.paths, self.ids = {}, {}
        for root in doc["roots"]:
            file, path = (self.rows[root]["file"], self.rows[root]["path"]) if root in self.rows else additions[root]
            self.locate(self.nodes[root], file, path)
        invariant(len(self.paths) == len(self.nodes) == len(set(self.ids.values())))
        if not self.direct:
            for annotation, params, info in self.plans:
                file = info["appFile"]
                self.transfer(source(file), annotation, params, info)
                core = self.nodes[info["helperId"]]
                slots = {n["attributes"]["name"]: n["id"] for n in children(self.nodes, core) if n["kind"] == "input"}
                bindings = {p["id"]: slots[p["attributes"]["name"]] for p in params
                            if p["attributes"]["name"] in slots}
                migrated = set(info["sites"])
                for key, row in self.rows.items():
                    if key in migrated or any(s.get("input") in bindings for s in row.get("inputSites", [])):
                        local = row["file"] == file and file in self.app.bindings
                        rewrite_calls(source(row["file"]), row, self.nodes[key], info["functionId"], core, bindings,
                                      local=local)
        self.app.info = info = self.plans[0][2]
        if len(self.plans) > 1:
            info["alsoChanged"] = [plan for _, _, plan in self.plans[1:]]
        changes = self.app.changes(project, {key: s.render() for key, s in self.sources.items() if s.edits})
        info["changedSources"] = sorted(changes)
        require(not a.app_file or info["changedSources"] == [self.app.paths[a.app_file]],
                "E_SCOPE 다른 파일의 호출도 바뀝니다. 앱 전체를 조회하고 --app-file 없이 검토하세요.")
        for file, updated in changes.items():
            (project.after/file).write_bytes(updated)
            project.saved.add(file)
            project.generated[file] = sha256(updated).hexdigest()
            if a.show:
                project.views[file] = dict(removed=[], source=updated.decode("utf-8-sig"))
        return info

    def locate(self, node, file, path):
        uid = node["id"]
        invariant(uid not in self.paths)
        self.paths[uid] = file, path
        self.ids[uid] = f"${self.numbers[file]}/{path}" if uid.startswith("$") else uid
        for edge in node["children"]:
            self.locate(self.nodes[edge["id"]], file, path + "-" + edge["positionKey"])

    def transfer(self, source, annotation, original, info):
        # The original function and its inputs stay in place. Insert the
        # forwarding return and the new header immediately before the body.
        helper = self.nodes[info["helperId"]]
        parts = children(self.nodes, helper)
        params = parts[:len(info["order"])]
        out, *body = parts[len(params):]
        wrapper = children(self.nodes, self.nodes[info["functionId"]])[-1]
        names = {n["attributes"]["name"]: n for n in original}

        def spelling(node, target):
            if info["appFile"] in self.app.bindings:
                self.app.copied_types[target["id"]] = node["id"]
                return declared_type(source.raw, self.rows[node["id"]].get("typeRange"))
            return type_text(node["attributes"]["type"], self.app.view["records"])
        lines = []

        def emit(n, text):
            uid = n["id"]
            suffix = "" if uid.startswith("$") else f' @id:"{uid}"'
            lines.append(f"{self.paths[uid][1]} {text}{suffix}")

        call = quote(helper["attributes"]["name"])
        args = []
        for key, ref in wrapper["attributes"]["value"][2]:
            name = self.rows[ref[1]]["display"]
            args.append(name + pin(key) + ":" + name + pin(ref[1]))
        emit(wrapper, f"반환 {call}{pin(helper['id'])}(" + ", ".join(args) + ")")
        call += annotation
        emit(helper, "함수 " + call)
        for param in params:
            a = param["attributes"]
            old = names[a["name"]]
            name = self.rows[old["id"]]["display"]
            emit(param, f"입력 {name} 종류:" + spelling(old, param))
        output = children(self.old, self.old[info["functionId"]])[len(original)]
        emit(out, "출력 " + spelling(output, out))
        start = source.starts[self.rows[body[0]["id"]]["line"]-1]
        source.replace(start, start, source.nl.join(line.encode() for line in lines)+source.nl)
        for head in body:
            for n in descend(self.nodes, head):
                key = n["id"]
                row = self.rows[key]
                source.replace(*source.number(row), self.paths[key][1])
                if "loopTargetRange" in row:
                    target = n["attributes"]["target"]
                    owner, path = self.paths[target]
                    invariant(owner == info["appFile"] and self.nodes[target]["kind"] == "loop")
                    source.replace(*row["loopTargetRange"], '"' + path + '"')

    def verify(self, project, checked):
        actual, _ = self.app.document(checked)
        require(len(actual) == len(self.nodes) and checked["records"] == self.app.view["records"],
                "E_INVERSE 변경한 앱의 선언 개수나 묶음이 달라졌습니다.")
        moved, shifts = [], {}
        for key, plan in self.nodes.items():
            row = actual.get(self.ids[key])
            require(row and row["node"] == rekey(plan, self.ids) and
                    (row["file"], row["path"]) == self.paths[key],
                    "E_INVERSE 입력 변경 계획과 실제 선언·입력값·호출·위치가 다릅니다.")
            if key in self.rows:
                before = self.rows[key]
                require(before.get("inferred") == row.get("inferred"), "E_TYPE 입력 변경 뒤 추론한 자료형이 다릅니다.")
                if before["path"] != row["path"]:
                    moved.append(dict(file=row["file"], before=[before["path"], before["line"]],
                                      after=[row["path"], row["line"]]))
                else:
                    shifts.setdefault(row["file"], []).append((before["line"], row["line"]-before["line"]))
        require(checked["effects"] == self.effects, "E_EFFECT 입력 변경 뒤 외부 작용이 다릅니다.")
        for _, _, info in self.plans:
            fn = self.nodes[info["functionId"]]
            params = [n for n in children(self.nodes, fn) if n["kind"] == "input"]
            entry = policy(project, project.after, fn, params)
            before = info["entryContract"]
            if self.direct:
                protect_entry(entry)
                modes = dict(zip(info["inputs"], before["modes"], strict=True))
                scope(entry == dict(before, modes=[modes[n] for n in info["order"]]))
            else:
                scope(entry == before)
        self.app.info["moved"] = moved
        # Encode runs of unchanged structural addresses as line offsets.
        runs = []
        for file, lines in shifts.items():
            previous = 0
            for line, delta in sorted(lines):
                if delta != previous:
                    runs.append(dict(file=file, fromLine=line, delta=delta))
                    previous = delta
        self.app.info["lineShifts"] = runs
