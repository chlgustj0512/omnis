"""Introduce a nominal value type at a field or input without implicit numeric casts."""
from collections import deque
from copy import deepcopy
import json

from refactor_ops import (Edit, children, descend, expressions, has_effect_primitive, index,
                          invariant, label, one, require)


def declaration(doc, name, module):
    return one((n for n in doc["nodes"] if n["kind"] in ("record", "function")
                and name in (n["id"], n["attributes"]["name"])
                and (module is None or n["attributes"].get("module") == module)), name)


def records(typ):
    if isinstance(typ, list):
        if typ[0] == "record":
            yield typ[1]
        else:
            for arg in typ[1:]:
                yield from records(arg)


def exposed(nodes, target):
    """Find contracts that contain the record, even inside collections and other records."""
    parents = {}
    for node in nodes.values():
        if node["kind"] in ("record", "function"):
            for part in children(nodes, node):
                if part["kind"] in ("field", "input", "output"):
                    for uid in records(part["attributes"]["type"]):
                        parents.setdefault(uid, set()).add(node["id"])
    seen, todo, exported = set(), [target], []
    while todo:
        uid = todo.pop()
        if uid in seen:
            continue
        seen.add(uid)
        root = nodes[uid]
        attrs = root["attributes"]
        if attrs.get("visibility") == "public" or (root["kind"] == "function" and "module" not in attrs):
            exported.append(label(root))
        todo.extend(parents.get(uid, ()))
    return sorted(exported)


def impact(project, path, doc, uid):
    data = json.loads(project.run("impact", path, doc["revision"], uid))
    invariant(data["revision"] == doc["revision"] and data["selected"]["id"] == uid)
    return {r["id"] for r in data["directUses"]}, {r["id"] for r in data["affectedRoots"]}


def analyze(project, path, doc, owner, member):
    nodes = index(doc)
    field = owner["kind"] == "record"
    kind = "field" if field else "input"
    picked = one((n for n in children(nodes, owner) if n["kind"] == kind
                  and member in (n["id"], n["attributes"]["name"])), member)
    key, uid = picked["id"], owner["id"]
    direct, roots = impact(project, path, doc, key)
    explicit, implicit, owners = set(), set(), set()
    counts = dict(reads=0, assignments=0, copies=0, defaults=0)

    def inspect(expr):
        if (field and expr[0] == "field" and expr[2] == key) or expr == ["ref", key]:
            counts["reads"] += 1
            explicit.add(site)
        if len(expr) == 3 and expr[:2] == ["record" if field else "call", uid]:
            if any(k == key for k, _ in expr[2]):
                counts["assignments"] += 1
                explicit.add(site)
            else:
                invariant(field)
                counts["defaults"] += 1
                implicit.add(site)
        if field and expr[0] == "copy" and any(k == key for k, _ in expr[2]):
            counts["copies"] += 1
            explicit.add(site)
        return expr

    for root in doc["roots"]:
        if nodes[root]["kind"] == "function":
            for n in descend(nodes, nodes[root]):
                site = n["id"]
                expressions(deepcopy(n), inspect)
                if site in explicit or site in implicit:
                    owners.add(root)

    # A field omitted at construction is absent from its direct references.
    # Confirm those constructors separately using the record's native impact.
    require(explicit == direct, "E_IMPACT 칸 또는 입력의 직접 참조가 실행기 조회와 다릅니다.")
    if implicit:
        uses, _ = impact(project, path, doc, uid)
        require(implicit <= uses, "E_IMPACT 생략된 칸의 생성 위치가 실행기 조회와 다릅니다.")
    if not field:
        owners.add(uid)
    info = dict(target=label(owner), member=picked["attributes"]["name"], kind=kind,
                originalType=picked["attributes"]["type"], directStatements=len(direct),
                memberSites=sorted(explicit | implicit), functions=sorted(label(nodes[k]) for k in owners),
                affected=sorted(label(nodes[k]) for k in roots),
                exposedBy=exposed(nodes, uid) if field else [], **counts)
    return picked, owners, info


def describe(info):
    noun = "칸" if info["kind"] == "field" else "입력"
    print(f'{info["target"]}의 {noun} {info["member"]}  ·  읽기 {info["reads"]}곳, '
          f'값 전달 {info["assignments"]}곳, 복사 시 지정 {info["copies"]}곳, '
          f'생략한 초기값 {info["defaults"]}곳')
    if info["functions"]:
        print("직접 관련 함수  " + ", ".join(info["functions"]))
    if info["exposedBy"]:
        print("외부에 보이는 자료형  ·  변경 중단  " + ", ".join(info["exposedBy"]))


class Value:
    def __init__(self, edit, picked, name):
        self.edit, self.owner = edit, edit.fn["id"]
        self.key = picked["id"]
        self.typ = deepcopy(picked["attributes"]["type"])
        self.shared = name.startswith("@")
        require(not edit.doc["extensions"], "E_EXTENSION 확장 정보의 자료형 의존 관계를 확인할 수 없습니다.")
        if self.shared:
            shape = declaration(edit.doc, name[1:], edit.module)
            parts = children(edit.nodes, shape)
            require(shape["kind"] == "record" and shape["id"] != self.owner and len(parts) == 1
                    and parts[0]["attributes"]["type"] == self.typ,
                    "E_VALUE_TYPE 같은 자료형의 칸이 하나인 다른 묶음을 지정하세요.")
            self.shape, self.slot = shape["id"], parts[0]["id"]
        else:
            self.slot = edit.add("field", dict(name="내용", type=deepcopy(self.typ)))
            self.shape = edit.add("record", dict(name=name), [self.slot])
        self.history = deque()
        self.passed = 0

    def wrap(self, value):
        # A field of this exact one-slot type is already carried in the desired
        # representation. Pass its base through once, without constructing a copy.
        ready = value[0] == "field" and value[2] == self.slot
        self.history.append(ready)
        if ready:
            self.passed += 1
            return value[1]
        return ["record", self.shape, [[self.slot, value]]]

    def unwrap(self, value, unread):
        invariant(self.history)
        if self.history.popleft():
            return unread(["field", value, self.slot])
        invariant(value[:2] == ["record", self.shape] and len(value[2]) == 1 and value[2][0][0] == self.slot)
        return value[2][0][1]

    def finish(self, info):
        shape = self.edit.nodes[self.shape]
        invariant(not self.history and children(self.edit.nodes, shape) == [self.edit.nodes[self.slot]])
        invariant(self.edit.nodes[self.slot]["attributes"]["type"] == self.typ)
        info.update(valueType=label(shape), typeId=self.shape, shared=self.shared,
                    passedThrough=self.passed)

    def field(self):
        edit = self.edit
        edit.nodes[self.key]["attributes"]["type"] = ["record", self.shape]
        omitted = deque()
        none = ["variant", self.typ, "none"]

        def change(expr):
            if expr[0] == "field" and expr[2] == self.key:
                return ["field", expr, self.slot]
            create = len(expr) == 3 and expr[:2] == ["record", self.owner]
            if create or expr[0] == "copy":
                found = False
                for pair in expr[2]:
                    if pair[0] == self.key:
                        pair[1] = self.wrap(pair[1])
                        found = True
                if create:
                    omitted.append(not found)
                    if not found:
                        invariant(self.typ[0] == "option" if isinstance(self.typ, list)
                                  else self.typ.startswith("option<"))
                        expr[2].append([self.key, self.wrap(deepcopy(none))])
            return expr

        for n in edit.original["nodes"]:
            expressions(edit.nodes[n["id"]], change)

        def undo(expr):
            if (expr[0] == "field" and expr[2] == self.slot
                    and expr[1][0] == "field" and expr[1][2] == self.key):
                return expr[1]
            create = len(expr) == 3 and expr[:2] == ["record", self.owner]
            if create or expr[0] == "copy":
                for pair in expr[2]:
                    if pair[0] == self.key:
                        pair[1] = self.unwrap(pair[1], undo)
                if create:
                    invariant(omitted)
                    if omitted.popleft():
                        invariant(expr[2][-1] == [self.key, none])
                        expr[2].pop()
            return expr

        restored = deepcopy(edit.nodes)
        invariant(restored[self.key]["attributes"]["type"] == ["record", self.shape])
        restored[self.key]["attributes"]["type"] = self.typ
        for node in restored.values():
            expressions(node, undo)
        invariant(not omitted)
        edit.conclude(restored)


def adapt_inputs(edit, selected):
    args = [n for n in children(edit.nodes, edit.fn) if n["kind"] == "input"]
    slots, reads = {}, {}
    for n in args:
        k, attrs = n["id"], deepcopy(n["attributes"])
        if k in selected:
            attrs["type"] = ["record", selected[k].shape]
        uid = slots[k] = edit.add("input", attrs)
        reads[k] = ["field", ["ref", uid], selected[k].slot] if k in selected else ["ref", uid]
    reverse = {v: k for k, v in slots.items()}

    def pack(pairs, *, entry=False):
        return [[slots[k], selected[k].wrap(value) if k in selected else value] for k, value in pairs]

    def unread(expr):
        if expr[0] == "field" and expr[1][0] == "ref":
            k = reverse.get(expr[1][1])
            if k in selected and expr == reads[k]:
                return ["ref", k]
        if expr[0] == "ref" and expr[1] in reverse and reverse[expr[1]] not in selected:
            return ["ref", reverse[expr[1]]]
        return expr

    def unpack(pairs):
        result = []
        for new, value in pairs:
            k = reverse[new]
            result.append([k, selected[k].unwrap(value, unread) if k in selected else value])
        return result

    base = edit.fn["attributes"]["name"] + "구현"
    taken = {n["attributes"]["name"] for n in (edit.nodes[k] for k in edit.doc["roots"])
             if n["attributes"].get("module") == edit.module}
    impl, i = base, 1
    while impl in taken:
        impl, i = base + str(i), i+1
    info = edit.adapt(impl, args, list(slots.values()), reads, pack, unpack, unread)
    for n in args:
        k = n["id"]
        expected = deepcopy(n["attributes"])
        if k in selected:
            expected["type"] = ["record", selected[k].shape]
        invariant(edit.nodes[slots[k]]["attributes"] == expected)
    return info


def specifications(args):
    pairs = []
    for spec in args:
        member, sep, typ = spec.partition("=")
        require(sep and member.strip() and typ.strip() and typ != "@" and "=" not in typ,
                "E_SPEC value 뒤에 묶음 또는 함수 이름과 '항목=새자료형' 또는 '항목=@기존묶음'을 쓰세요.")
        pairs.append((member, typ))
    return pairs


def apply(project):
    a = project.a
    specs = specifications([a.item] + ([a.name] if a.name is not None else []) + a.more)
    file, doc, path, owner = project.subject(value=True)
    total = len(doc["nodes"])
    changes, affected = {}, set()
    for member, name in specs:
        picked, owners, info = analyze(project, path, doc, owner, member)
        require(picked["id"] not in changes, "E_SPEC 같은 항목을 두 번 지정했습니다. " + member)
        require(not info["exposedBy"], "E_EXPOSED 공개 자료형이나 입출력을 바꿉니다. " + ", ".join(info["exposedBy"]))
        changes[picked["id"]] = (picked, name, info)
        affected.update(owners)

    effects = has_effect_primitive(doc)
    if effects:
        for uid in affected:
            project.pure(path, uid)
    report = dict(members=[info for _, _, info in changes.values()], preservedIds=total)
    if owner["kind"] == "record":
        # Each inverse must restore exactly the preceding tree. Do not publish
        # intermediate shapes or expose a partial set of replacements.
        for picked, name, info in changes.values():
            value = Value(Edit(doc, owner), picked, name)
            value.field()
            value.finish(info)
    else:
        entry = (doc["packageId"], owner["id"])
        require(entry not in project.adapted, "E_SPEC 같은 함수의 입력을 한 value 단계에 함께 지정하세요.")
        project.adapted.add(entry)
        edit = Edit(doc, owner)
        selected = {k: Value(edit, picked, name) for k, (picked, name, _) in changes.items()}
        report.update(adapt_inputs(edit, selected))
        invariant(set(report["callerIds"]) | {owner["id"]} == affected)
        invariant(all(m["assignments"] == report["calls"] for m in report["members"]))
        for k, value in selected.items():
            value.finish(changes[k][2])
    report["addedIds"] = len(doc["nodes"]) - total
    candidate = project.write(file, doc)
    if effects:
        for uid in affected:
            project.pure(candidate, uid)
    return report
