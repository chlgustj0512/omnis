"""Lift explicitly selected, equivalent app calculations into one linked module."""
from collections import Counter
from hashlib import sha256
import json
import re
from unicodedata import normalize

from refactor_fold import visible_fields
from refactor_ops import Edit, children, compound, index, invariant, one, ordinary, require, rewrite, via_inputs
from refactor_scope import identity


def checked(info, owner, selector, source_hash, lock_hash, size, pos):
    require(info["format"] == "omnis-linked-value/1" and
            info["sourceTextSha256"] == source_hash and
            info["lockSha256"] == lock_hash,
            "E_STALE 계산을 조회한 앱 또는 연결 정보가 달라졌습니다.")
    fn = info["owner"]
    selected = fn.get("module", "") + ("::" if "module" in fn else "") + fn["name"]
    require(selected == owner and info["site"]["path"].startswith(fn["path"] + "-"),
            "E_SCOPE 선택한 함수 밖의 문장입니다.")
    key = normalize("NFC", selector.partition(".")[0])
    site = info["site"]
    require(key == site.get("id") or (site["kind"] == "return" if key in ("반환", "@return")
                                     else key == site.get("name")), "E_SCOPE 요청한 문장이 아닙니다.")
    start, end = info["startByte"], info["endByte"]
    invariant(0 <= start < end <= size)
    return info, (pos + start, pos + end)


def portable(kind):
    # Do not copy a nominal type or turn a resource owner into an argument.
    require(isinstance(kind, str) and not any(k in kind for k in ("channel.", "task", "file.reader", "file.source", "file.receiver")),
            "E_CAPTURE 앱 전용 묶음이나 자원 권한을 공용 함수의 입력으로 이동할 수 없습니다.")
    return kind


def checked_number(expr):
    """Validate the already typed result tree. Only E_RANGE can escape it.

    Reads passed to the helper may be evaluated before an earlier failure.
    Limit those reads to scalar variables, never effectful expressions.
    Ordinary integer arithmetic, widening and calls can stop independently.
    """
    def operand(e):
        ordinary(e)
        if e[0] == "propagate":
            checked_number(e[1])
        elif e[0] == "machine" and e[2] == "of":
            operand(e[3])
        else:
            literal = e[0] == "unary" and e[1] in ("+", "-") and e[2][0] == "integer"
            require(e[0] in ("ref", "integer") or literal,
                    "E_SHARE 범위 검사에 앞서 실행되는 호출이나 별도 계산을 이동할 수 없습니다.")

    ordinary(expr)
    if expr[0] == "machine" and expr[2] == "checked":
        operand(expr[3])
    elif expr[0] == "binary" and expr[1] in ("+", "-", "*"):
        operand(expr[2])
        operand(expr[3])
    elif expr[0] == "unary" and expr[1] == "-":
        operand(expr[2])
    else:
        require(False, "E_SHARE 고정 폭 수의 범위 실패만 호출자에게 돌려줄 수 있습니다.")


def bind_reads(info):
    # Only paths rooted in a variable may stay at the call site. A call,
    # conversion or propagation under a field can fail or have effects.
    variables, fields = iter(info["reads"]), iter(info.get("fields", ()))
    slots, captures = {}, []

    def declaration(rows, key):
        row = next(rows, None)
        require(isinstance(row, dict) and row.get("key") == key,
                "E_CAPTURE 식에서 읽는 선언이나 묶음 칸을 확인하지 못했습니다.")
        return row

    # Arguments are evaluated eagerly. Do not add a field read on a path
    # that used to short-circuit or return an earlier failure.
    may_return = False

    def bind(e, conditional=False):
        nonlocal may_return
        if not isinstance(e, list) or not e:
            return e
        if e[0] not in ("ref", "field"):
            short = e[0] == "binary" and e[1] in ("and", "or")
            parts = [bind(part, conditional or (short and i == 3)) for i, part in enumerate(e)]
            if e[0] == "propagate":
                may_return = True
            return parts
        # Compiler visits outer fields first. Reconstruct from the root
        # and check the owner of every field in this application's tree.
        base, suffix = e, []
        while base[0] == "field":
            suffix.append(declaration(fields, base[2]))
            base = base[1]
        require(base[0] == "ref", "E_CAPTURE 변수에서 직접 읽는 칸만 입력으로 분리할 수 있습니다.")
        path = [declaration(variables, base[1])]
        for field in reversed(suffix):
            invariant(path[-1]["type"] == ["record", field["record"]])
            path.append(field)
        key = tuple(p["key"] for p in path)
        slot = slots.setdefault(key, len(slots))
        if slot == len(captures):
            require(not suffix or not (conditional or may_return),
                    "E_SHARE 조건이나 실패에 따라 건너뛰는 칸 읽기를 앞당길 수 없습니다.")
            captures.append(dict(path=path, argument=e, type=portable(path[-1]["type"]),
                                 name=".".join(p["name"] for p in path)))
        else:
            invariant(captures[slot]["path"] == path)
        return ["ref", slot]

    body = bind(info["expression"])
    invariant(not list(variables) and not list(fields))
    return body, captures


def input_names(captures):
    # Prefer the leaf. Qualify colliding fields without renaming locals.
    leaves = [r["path"][-1]["name"] for r in captures]
    used, names = Counter(leaves), []
    for item, name in zip(captures, leaves, strict=True):
        if len(item["path"]) > 1 and used[name] > 1:
            prefix = "_".join(p["name"] for p in item["path"])
            name = prefix
            i = 2
            while name in used:
                name = f"{prefix}_{i}"
                i += 1
            used[name] = 1
        names.append(name)
    return names


def shape(info):
    expr, captures = bind_reads(info)
    kinds = [r["type"] for r in captures]
    output = portable(info["type"])
    forward = expr[0] == "propagate"
    if forward:
        expr, output = expr[1], compound("result", output, "text")
    if expr[0] != "ref" and re.fullmatch(r"result<(?:un)?signed<[0-9]+>,text>", output):
        checked_number(expr)
        return (expr, kinds, output), captures, forward
    require(not forward, "E_SHARE 고정 폭 수의 범위 실패만 호출자에게 돌려줄 수 있습니다.")

    def lift(e):
        ordinary(e)
        supported = e[0] in ("ref", "integer", "rational", "boolean", "logic", "text", "bits", "unary",
                             "length", "file.chunk_length", "file.chunk_at", "text.byte_length")
        if e[0] == "binary":
            supported = e[1] in ("+", "-", "*", "=", "!=", "<", ">", "<=", ">=", "and", "or")
        require(supported, "E_SHARE 호출·전파·실패 위치를 옮길 수 있는 식은 공유하지 않습니다.")
        return e

    return (rewrite(expr, lift), kinds, output), captures, False


def quote(name):
    if name.isidentifier():
        return name
    return '`' + json.dumps(name, ensure_ascii=False)[1:-1].replace('`', '\\`') + '`'


def call_text(alias, name, helper, inputs, captures, pinned, original):
    # Keep explicit bindings when the edited statement was already pinned.
    def spelling(label, uid):
        return quote(label) + (f'@"{uid}"' if pinned else "")

    args = [spelling(label, uid) + ":" + ".".join(reference(p) for p in row["path"])
            for (label, uid), row in zip(inputs, captures)]
    # Preserve the physical line numbers of statements after a multi-line value.
    breaks = re.findall(r"\r?\n[ \t]*", original.decode())
    return f"{quote(alias)}::{spelling(name, helper)}(" + "".join(breaks) + ",".join(args) + ")"


def reference(row):
    suffix = "" if row["key"] == row["path"] else '@"' + row["key"] + '"'
    return row["display"] + suffix


def create_helper(doc, module, name, signature, names):
    nodes = index(doc)
    representative = next((nodes[k] for k in doc["roots"] if nodes[k]["attributes"].get("module") == module), None)
    require(representative, "E_MODULE 공용 모듈을 찾지 못했습니다.")
    edit = Edit(doc, representative)
    body, kinds, output = signature
    require(len(set(names)) == len(names), "E_CAPTURE 같은 이름의 입력을 구별할 수 없습니다.")
    inputs = [edit.add("input", dict(name=n, type=t)) for n, t in zip(names, kinds)]
    mapping = {i: ["ref", uid] for i, uid in enumerate(inputs)}
    out = edit.add("output", dict(type=output))
    ret = edit.add("return", dict(value=rewrite(body, lambda e: via_inputs(e, mapping))))
    uid = edit.add("function", dict(name=name), [*inputs, out, ret])
    edit.nodes[uid]["attributes"]["visibility"] = "public"
    edit.conclude(edit.nodes)
    return uid, inputs


class Share:
    def __init__(self, project):
        a = project.a
        alias, _, self.name = a.target.rpartition("::")
        require(alias and self.name and "::" not in alias, "E_ALIAS 공용 함수의 별명::새이름을 지정하세요.")
        target = project.alias(alias)
        self.pair = identity(target)
        self.module = target["module"]
        self.file = project.libs[self.pair]
        self.sites = {}
        self.signature = None
        self.edits = {}
        self.requests = {project.app: [(project.lock, alias, a.item, a.name)]}
        self.answers = {}
        self.prepared = {}
        for path, owner, selector in a.also:
            if path == "@main":
                app, lock, other = project.app, project.lock, alias
            else:
                app = project.scope.option(path, ".omni") if project.scope else path
                require(app in project.consumers, f"E_SCOPE 같은 판본을 쓰는 추가 앱을 지정하세요. {app}")
                lock, links = project.consumers[app]
                other = one((k for k, r in links.items()
                             if identity(r) == self.pair and r["module"] == self.module), self.module)
            self.requests.setdefault(app, []).append((lock, other, owner, selector))

    def build(self, project, directory, image, app, lock, args):
        # The compiler checks the lock's package revisions and resolves
        # every selection in the exact tree used to write this private image.
        source = (directory/app).read_bytes()
        expected = project.checked if directory == project.base else project.checked | project.generated
        require(sha256(source).hexdigest() == expected[app], f"E_SCOPE 검토 범위 밖의 변경입니다. {app}")
        text = source.removeprefix(b"\xef\xbb\xbf")
        source_hash = sha256(text).hexdigest()
        key = f"v1.{source_hash}.{expected[lock]}"
        queries = [(owner, selector) for _, _, owner, selector in self.requests[app]]
        flags = [s for owner, selector in queries for s in ("--linked-value", owner, selector)]
        report = json.loads(project.run("build", directory/app, image, *args, "--expect-inputs", key, *flags),
                            object_pairs_hook=visible_fields)
        linked = report.get("linkedValues")
        require(isinstance(linked, dict) and isinstance(linked.get("imageSha256"), str),
                "E_STALE 계산을 조회한 실행 파일을 식별할 수 없습니다.")
        items = linked.get("items")
        require(isinstance(items, list) and len(items) == len(queries) and
                all(isinstance(row, dict) and (row.get("owner"), row.get("selector")) == query
                    and isinstance(row.get("value"), dict) for row, query in zip(items, queries)),
                "E_COVERAGE 조회를 요청한 계산과 빌드 기록이 다릅니다.")
        self.answers[app] = [checked(row["value"], owner, selector, source_hash, expected[lock], len(text), len(source)-len(text))
                             for row, (owner, selector) in zip(items, queries, strict=True)]
        invariant(app not in self.prepared)
        self.prepared[app] = image, linked["imageSha256"]

    def select(self, app, lock, alias, owner, selector, info, span):
        signature, captures, forward = shape(info)
        if self.signature is None:
            self.signature = signature
            self.names = input_names(captures)
        require(signature == self.signature, f"E_DIFFERENT {app}의 계산식 또는 입출력 자료형이 다릅니다.")
        self.sites.setdefault(app, []).append((span, lock, alias, owner, selector, info, captures, forward))

    def apply(self, project):
        for app, requests in self.requests.items():
            for request, answer in zip(requests, self.answers.pop(app), strict=True):
                self.select(app, *request, *answer)
        doc, _ = project.read(self.file)
        self.helper, self.inputs = create_helper(doc, self.module, self.name, self.signature, self.names)
        project.write(self.file, doc)
        self.package = (project.after / self.file).read_bytes()
        sites = []
        for app, rows in self.sites.items():
            source = (project.base / app).read_bytes()
            bound = len(source)
            preview = []
            for (start, end), _, alias, owner, selector, info, captures, forward in sorted(rows, key=lambda r: r[0], reverse=True):
                require(end <= bound, "E_SCOPE 같은 식을 두 번 또는 겹쳐서 지정했습니다.")
                bound = start
                call = call_text(alias, self.name, self.helper, zip(self.names, self.inputs),
                                 captures, "id" in info["site"], source[start:end])
                if forward:
                    keyword = "propagate" if source[start:end].lstrip().startswith(b"propagate") else "전파"
                    call = f"{keyword}({call})"
                preview.append(f"{owner} {selector} → {call}")
                source = source[:start] + call.encode() + source[end:]
                sites.append(dict(app=app, owner=info["owner"], site=info["site"], selector=selector,
                                  alias=alias, arguments=[r["name"] for r in captures], propagates=forward))
            (project.after / app).write_bytes(source)
            self.edits[app] = project.generated[app] = sha256(source).hexdigest()
            project.saved.add(app)
            if project.a.show:
                project.views[app] = dict(removed=[], source="\n".join(reversed(preview)))
        result = index(doc)[self.helper]["children"][-1]["id"]
        return dict(helper=project.a.target, helperId=self.helper, returnId=result, captured=self.names, sites=sites,
                    package=self.file, originalRevision=self.pair[1], calls=len(sites))

    def verify(self, project):
        # Successful sample runs do not establish the edited location or the
        # binding. Ask the compiler about the published candidate again.
        raw = (project.after / self.file).read_bytes()
        invariant(raw == self.package)
        nodes = index(json.loads(raw))
        *params, out, ret = children(nodes, nodes[self.helper])
        invariant([p["id"] for p in params] == self.inputs and out["attributes"]["type"] == self.signature[2])
        for i, (app, rows) in enumerate(self.sites.items()):
            require(sha256((project.after / app).read_bytes()).hexdigest() == self.edits[app],
                    f"E_SCOPE 지정한 계산 밖의 변경입니다. {app}")
            project.build(project.after, project.work/f"shared-{i}.obc", app, rows[0][1])
            for row, (info, _) in zip(rows, self.answers.pop(app), strict=True):
                *_, old, captures, forward = row
                args = [[uid, r["argument"]] for uid, r in zip(self.inputs, captures, strict=True)]
                invariant(all(info[k] == old[k] for k in ("owner", "site", "type")))
                call = ["call", self.helper, args]
                expected = ["propagate", call] if forward else call
                invariant(info["expression"] == expected and bind_reads(info)[1] == captures)
                bindings = dict(args)
                restored = rewrite(ret["attributes"]["value"], lambda e: via_inputs(e, bindings))
                invariant((["propagate", restored] if forward else restored) == old["expression"])
