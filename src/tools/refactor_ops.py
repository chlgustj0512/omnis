"""Structure-preserving operations on compiler-checked ONS documents."""
from copy import deepcopy
from hashlib import sha256
import json
import uuid


class Refusal(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Refusal(message)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def serialize(doc):
    doc["nodes"].sort(key=lambda n: n["id"])
    doc["roots"].sort()
    doc.pop("revision", None)
    doc["revision"] = sha256(encode(doc)).hexdigest()
    return encode(doc)


def index(doc):
    return {node["id"]: node for node in doc["nodes"]}


def children(nodes, node):
    return [nodes[c["id"]] for c in node["children"]]


def descend(nodes, node):
    yield node
    for child in children(nodes, node):
        yield from descend(nodes, child)


def links(ids):
    return [{"id": uid, "positionKey": str(i)} for i, uid in enumerate(ids, 1)]


def one(items, what):
    found = list(items)
    require(found, f"E_MISSING {what}을 찾지 못했습니다.")
    require(len(found) == 1, f"E_AMBIGUOUS {what}이 여러 곳입니다. 소속이나 고정 ID로 구별하세요.")
    return found[0]


def function(doc, name, module):
    return one((n for n in doc["nodes"] if n["kind"] == "function"
                and name in (n["id"], n["attributes"]["name"])
                and (module is None or n["attributes"].get("module") == module)), name)


def label(node):
    a = node["attributes"]
    return (a["module"] + "::" if "module" in a else "") + a["name"]


def rewrite(value, visit):
    # ONS expressions, argument lists and bindings are arrays. Do not visit
    # extension objects, untyped strings, declaration attributes or raw UUIDs.
    if not isinstance(value, list):
        return value
    parts = [rewrite(v, visit) for v in value]
    return visit(parts) if parts and isinstance(parts[0], str) else parts


def expressions(node, visit):
    attrs = node["attributes"]
    for key in ("value", "test", "items", "count"):
        if key in attrs:
            attrs[key] = rewrite(attrs[key], visit)


def has_effect_primitive(doc):
    def contains(value):
        if isinstance(value, list):
            return any(contains(v) for v in value)
        return isinstance(value, str) and value.startswith(("file.", "task.", "channel."))

    return any(contains(v) for n in doc["nodes"] for v in n["attributes"].values())


def ordinary(expr):
    require(not expr[0].startswith(("file.", "channel.", "task.")),
            "E_EFFECT 이 작업은 파일·통신·작업을 다루는 식을 옮기지 않습니다.")
    return expr


def via_inputs(expr, mapping):
    if expr[0] == "ref" and expr[1] in mapping:
        return mapping[expr[1]]
    return expr


def invariant(condition):
    require(condition, "E_INVERSE 변경한 구조를 원래 선언과 호출 순서로 되돌려 대조하지 못했습니다.")


class Edit:
    def __init__(self, doc, fn):
        self.doc = doc
        self.original = deepcopy(doc)
        self.nodes = index(doc)
        self.fn = fn
        self.new = set()
        self.module = fn["attributes"].get("module")

    def add(self, kind, attrs, ids=()):
        uid = str(uuid.uuid4())
        invariant(uid not in self.nodes and uid != self.doc["packageId"])
        node = dict(id=uid, kind=kind, attributes=attrs, children=links(ids))
        if kind in ("record", "function"):
            name = attrs["name"]
            require(not any(n["attributes"].get("module") == self.module
                            and n["attributes"]["name"] == name
                            for n in (self.nodes[i] for i in self.doc["roots"])),
                    f"E_NAME {name} 선언이 이미 있습니다.")
            if self.module:
                scope = self.fn["attributes"]["visibility"]
                attrs.update(module=self.module, visibility="module" if scope == "module" else "package")
            self.doc["roots"].append(uid)
        self.new.add(uid)
        self.nodes[uid] = node
        self.doc["nodes"].append(node)
        return uid

    def conclude(self, restored):
        # No unrelated change may survive undoing exactly the selected rule.
        invariant({k: n for k, n in restored.items() if k not in self.new} == index(self.original))
        invariant([k for k in self.doc["roots"] if k not in self.new] == self.original["roots"])

    def extract(self, selector, name, checked_types):
        """Lift one initializer or return, passing free reads in first-use order."""
        scope = list(descend(self.nodes, self.fn))
        def selected(n):
            if n["kind"] not in ("return", "const", "var"):
                return False
            if n["id"] == selector:
                return True
            if selector in ("반환", "@return"):
                return n["kind"] == "return"
            return n["attributes"].get("name") == selector

        site = one(filter(selected, scope), selector)
        inputs, captures, bindings = {}, [], []
        def inferred(node):
            declared = node["attributes"].get("type")
            if declared:
                return declared
            info = checked_types.get(node["id"], {})
            require(info.get("state") == "checked", "E_TYPE 확인한 자료형이 없습니다.")
            if not info["records"]:
                return info["canonical"]
            # A direct nominal type has one compiler-resolved record leaf.
            # Never look up a record by its spelling or drop outer type constructors.
            record = info["records"][0]
            require(len(info["records"]) == 1 and info["canonical"] == record["name"]
                    and self.nodes[record["id"]]["kind"] == "record",
                    "E_TYPE 이 복합 자료형을 고정 ID와 함께 옮길 수 없습니다.")
            return ["record", record["id"]]

        def lift(expr):
            ordinary(expr)
            require(expr[0] != "propagate", "E_CONTROL 실패를 바깥으로 전파하는 식은 분리할 수 없습니다.")
            if expr[0] == "ref" and expr[1] not in inputs:
                src = self.nodes[expr[1]]
                require(src["kind"] in ("input", "const", "var"), "E_CAPTURE 반복·분기 전용 이름입니다.")
                key = src["attributes"]["name"]
                uid = self.add("input", dict(name=key, type=inferred(src)))
                inputs[src["id"]] = ["ref", uid]
                captures.append(key)
                bindings.append([uid, expr])
            return via_inputs(expr, inputs)

        body = rewrite(site["attributes"]["value"], lift)
        result_type = (one((c for c in children(self.nodes, self.fn) if c["kind"] == "output"),
                           "출력")["attributes"]["type"] if site["kind"] == "return" else inferred(site))
        out = self.add("output", dict(type=result_type))
        ret = self.add("return", dict(value=body))
        helper = self.add("function", dict(name=name), [k for k, _ in bindings] + [out, ret])
        site["attributes"]["value"] = ["call", helper, bindings]

        restored = deepcopy(self.nodes)
        call = restored[site["id"]]["attributes"]["value"]
        original_refs = dict(call[2])
        invariant(call[:2] == ["call", helper] and all(v[0] == "ref" for v in original_refs.values()))
        restored[site["id"]]["attributes"]["value"] = rewrite(
            restored[ret]["attributes"]["value"], lambda e: via_inputs(e, original_refs))
        self.conclude(restored)
        return dict(function=label(self.fn), site=site["id"], helper=label(self.nodes[helper]),
                    captured=captures, calls=1)

    def bundle(self, record, impl):
        """Pass a record to the new core. Retain the public entry and all old IDs."""
        parts = children(self.nodes, self.fn)
        args = [n for n in parts if n["kind"] == "input"]
        require(len(args) >= 2, "E_INPUTS 묶을 입력이 두 개 이상 필요합니다.")
        output = parts[len(args)]
        invariant(output["kind"] == "output")
        start = len(args) + 1
        original = self.fn["id"]
        members = {a["id"]: self.add("field", deepcopy(a["attributes"])) for a in args}
        shape = self.add("record", dict(name=record), members.values())
        local = {n["attributes"].get("name") for n in descend(self.nodes, self.fn)}
        param = "묶은값"
        while param in local:
            param += "_"
        formal = self.add("input", dict(name=param, type=["record", shape]))
        result = self.add("output", deepcopy(output["attributes"]))
        core = self.add("function", dict(name=impl), [formal, result] + [n["id"] for n in parts[start:]])
        reads = {k: ["field", ["ref", formal], v] for k, v in members.items()}

        def grouped(pairs):
            invariant(len(pairs) == len(members) and {k for k, _ in pairs} == members.keys())
            # Keep evaluation order, even for out-of-declaration-order named arguments.
            fields = [[members[key], val] for key, val in pairs]
            return ["call", core, [[formal, ["record", shape, fields]]]]

        sites = []
        for node in self.original["nodes"]:
            actual = self.nodes[node["id"]]
            def group(expr):
                if expr[:2] == ["call", original]:
                    sites.append(actual["id"])
                    return grouped(expr[2])
                return via_inputs(expr, reads)
            expressions(actual, group)

        wrapper = self.add("return", dict(value=grouped([[k, ["ref", k]] for k in members])))
        prefix = self.fn["children"][:start]
        self.fn["children"] = prefix + [{"id": wrapper, "positionKey": str(int(prefix[-1]["positionKey"]) + 1)}]

        restored = deepcopy(self.nodes)
        reverse = {v: k for k, v in members.items()}
        def ungroup(expr):
            if expr[:2] == ["field", ["ref", formal]]:
                return ["ref", reverse[expr[2]]]
            if expr[:2] == ["call", core]:
                invariant(len(expr[2]) == 1 and expr[2][0][0] == formal)
                data = expr[2][0][1]
                invariant(data[:2] == ["record", shape])
                return ["call", original, [[reverse[k], value] for k, value in data[2]]]
            return expr

        for uid, node in restored.items():
            if uid not in self.new or uid == wrapper:
                expressions(node, ungroup)
        invariant(restored[wrapper]["attributes"]["value"] == ["call", original, [[k, ["ref", k]] for k in members]])
        body = restored[core]["children"][2:]
        edges = index(self.original)[original]["children"][start:]
        invariant([c["id"] for c in body] == [c["id"] for c in edges])
        restored[original]["children"] = prefix + edges
        self.conclude(restored)
        return dict(function=label(self.fn), helper=label(self.nodes[core]), record=record,
                    fields=[a["attributes"]["name"] for a in args], calls=len(sites),
                    sites=sites, retainedEntry=True)


def move_module(source, target, module):
    """Move an entire independent module. Both package identities survive."""
    require(source is not target, "E_SAME 두 별명이 같은 패키지입니다.")
    require(not source["extensions"] and not target["extensions"],
            "E_EXTENSION 패키지 확장 정보의 이동 규칙이 없습니다.")
    left, right = index(source), index(target)
    require(not any(right[k]["attributes"].get("module") == module for k in target["roots"]),
            "E_MODULE 목적지에 같은 모듈이 있습니다.")
    roots = [k for k in source["roots"] if left[k]["attributes"].get("module") == module]
    require(0 < len(roots) < len(source["roots"]),
            "E_EMPTY 마지막 모듈을 옮기면 기존 패키지가 사라집니다.")
    moved = {n["id"] for k in roots for n in descend(left, left[k])}
    require(not moved.intersection(right), "E_ID 서로 다른 선언이 같은 번호를 사용합니다.")
    # A legitimate package-local reference cannot turn into a new reference
    # across packages. Only the app may link external modules.
    def check_edges(value, inside):
        if isinstance(value, list):
            if value and value[0] == "text":
                return
            for item in value:
                check_edges(item, inside)
        elif isinstance(value, str) and value in left:
            require((value in moved) == inside, "E_BOUNDARY 이동 경계를 넘는 선언 참조가 있습니다.")

    for uid, n in left.items():
        for key, value in n["attributes"].items():
            if key not in ("name", "visibility", "module"):
                check_edges(value, uid in moved)
    target["nodes"].extend(left[k] for k in moved)
    source["nodes"] = [n for n in source["nodes"] if n["id"] not in moved]
    target["roots"].extend(roots)
    source["roots"] = [k for k in source["roots"] if k not in moved]
    source["formatVersion"] = 2 if any("module" in left[k]["attributes"] for k in source["roots"]) else 1
    invariant(index(source) | index(target) == left | right)
    return dict(module=module, declarations=[label(left[k]) for k in roots], nodes=len(moved),
                source=source["packageId"], destination=target["packageId"])
