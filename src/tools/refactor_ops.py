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


TYPE_ERROR = "E_TYPE 계산 결과의 자료형과 고정 ID를 확인하지 못했습니다. 종류를 명시하세요."


def compound(head, *arguments):
    # ONS stores nominal types as trees, but standard types as one canonical string.
    if any(isinstance(arg, list) for arg in arguments):
        return [head, *arguments]
    return head + "<" + ",".join(map(str, arguments)) + ">"


def arguments(typ, family):
    if isinstance(typ, list):
        require(typ[0] == family, TYPE_ERROR)
        return typ[1:]
    require(typ.startswith(family+"<") and typ.endswith(">"), TYPE_ERROR)
    body = typ[len(family)+1:-1]
    parts, start, level = [], 0, 0
    for i, char in enumerate(body):
        if char == "," and level == 0:
            parts.append(body[start:i])
            start = i+1
        level += (char == "<") - (char == ">")
        require(level >= 0, TYPE_ERROR)
    require(level == 0, TYPE_ERROR)
    return parts + [body[start:]]


def checked_type(nodes, info):
    """Use the compiler's record leaves in the order emitted by locate, never a global name search."""
    require(info.get("state") == "inferred", TYPE_ERROR)
    records = iter(info["records"])
    current = next(records, None)

    def parse(text):
        nonlocal current
        if current:
            record = nodes.get(current["id"])
            require(record and record["kind"] == "record", TYPE_ERROR)
            if text == label(record):
                require(text not in ("integer", "rational", "text", "boolean", "logic")
                        and not any(c in text for c in "<>,"), TYPE_ERROR)
                current = next(records, None)
                return ["record", record["id"]]
        head, sep, _ = text.partition("<")
        if not sep or not current:
            return text
        parts = arguments(text, head)
        if head == "array":
            return compound(head, parse(parts[0]), int(parts[1]))
        return compound(head, *(parse(arg) for arg in parts))

    result = parse(info["canonical"])
    require(current is None, TYPE_ERROR)
    return result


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
            return checked_type(self.nodes, checked_types.get(node["id"], {}))

        def lift(expr):
            ordinary(expr)
            require(expr[0] != "propagate", "E_CONTROL 실패를 바깥으로 전파하는 식은 분리할 수 없습니다.")
            if expr[0] == "ref" and expr[1] not in inputs:
                src = self.nodes[expr[1]]
                require(src["kind"] in ("input", "const", "var", "loop", "case"), "E_CAPTURE 값 선언이 아닙니다.")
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

    def bundle(self, record, impl, fields=None):
        """Group selected inputs. Retain the public entry and argument order at every site."""
        parts = children(self.nodes, self.fn)
        args = [n for n in parts if n["kind"] == "input"]
        require(len(args) >= 2, "E_INPUTS 묶을 입력이 두 개 이상 필요합니다.")
        original = self.fn["id"]
        output = parts[len(args)]
        invariant(output["kind"] == "output")
        start = len(args) + 1
        names = {a["attributes"]["name"] for a in args}
        if fields is not None:
            require(set(fields) <= names, "E_FIELDS 없는 입력입니다. " + ", ".join(sorted(set(fields) - names)))
            require(len(fields) == len(set(fields)) and len(fields) >= 2,
                    "E_FIELDS 서로 다른 입력을 두 개 이상 지정하세요.")
        chosen = set(fields) if fields is not None else names
        selected = [a for a in args if a["attributes"]["name"] in chosen]
        members = {a["id"]: self.add("field", deepcopy(a["attributes"])) for a in selected}
        shape = self.add("record", dict(name=record), members.values())
        local = {n["attributes"].get("name") for n in descend(self.nodes, self.fn)}
        param = "묶은값"
        while param in local:
            param += "_"
        formal = self.add("input", dict(name=param, type=["record", shape]))
        separate = {a["id"]: self.add("input", deepcopy(a["attributes"])) for a in args if a["id"] not in members}
        signature = []
        for arg in args:
            slot = separate.get(arg["id"], formal)
            if slot != formal or formal not in signature:
                signature.append(slot)
        result = self.add("output", deepcopy(output["attributes"]))
        core = self.add("function", dict(name=impl), signature + [result] + [n["id"] for n in parts[start:]])
        reads = {k: ["field", ["ref", formal], v] for k, v in members.items()}
        reads.update({k: ["ref", v] for k, v in separate.items()})
        arg_ids = [a["id"] for a in args]

        def grouped(pairs):
            invariant(len(pairs) == len(args) and {k for k, _ in pairs} == reads.keys())
            values = [[members[k], v] for k, v in pairs if k in members]
            packed = []
            placed = False
            for k, v in pairs:
                if k in separate:
                    packed.append([separate[k], v])
                elif not placed:
                    packed.append([formal, ["record", shape, values]])
                    placed = True
            return ["call", core, packed]

        sites, forwarded = [], []
        for node in self.original["nodes"]:
            actual = self.nodes[node["id"]]
            def group(expr):
                if expr[:2] == ["call", original]:
                    positions = [i for i, (k, _) in enumerate(expr[2]) if k in members]
                    invariant(len(positions) == len(members))
                    # Gathering non-adjacent arguments would run a later expression early.
                    # Let the existing entry evaluate all arguments first, even in recursion.
                    if positions[-1] - positions[0] + 1 != len(positions):
                        forwarded.append(actual["id"])
                        return expr
                    sites.append(actual["id"])
                    return grouped(expr[2])
                return via_inputs(expr, reads)
            expressions(actual, group)

        # The wrapper receives fully evaluated values. It only reads its own inputs.
        wrapper = self.add("return", dict(value=grouped([[k, ["ref", k]] for k in arg_ids])))
        prefix = self.fn["children"][:start]
        self.fn["children"] = prefix + [{"id": wrapper, "positionKey": str(int(prefix[-1]["positionKey"]) + 1)}]

        restored = deepcopy(self.nodes)
        reverse = {v: k for k, v in members.items()}
        plain = {v: k for k, v in separate.items()}
        def ungroup(expr):
            if expr[:2] == ["field", ["ref", formal]]:
                return ["ref", reverse[expr[2]]]
            if expr[0] == "ref" and expr[1] in plain:
                return ["ref", plain[expr[1]]]
            if expr[:2] == ["call", core]:
                invariant(len(expr[2]) == len(signature) and {k for k, _ in expr[2]} == set(signature))
                pairs = []
                for k, value in expr[2]:
                    if k == formal:
                        invariant(value[:2] == ["record", shape])
                        pairs.extend([reverse[field], v] for field, v in value[2])
                    else:
                        pairs.append([plain[k], value])
                return ["call", original, pairs]
            return expr

        for uid, node in restored.items():
            if uid not in self.new or uid == wrapper:
                expressions(node, ungroup)
        delegated = restored[wrapper]["attributes"]["value"]
        invariant(delegated[:2] == ["call", original] and len(delegated[2]) == len(arg_ids)
                  and dict(delegated[2]) == {k: ["ref", k] for k in arg_ids})
        body = restored[core]["children"][len(signature)+1:]
        edges = index(self.original)[original]["children"][start:]
        invariant([c["id"] for c in body] == [c["id"] for c in edges])
        restored[original]["children"] = prefix + edges
        self.conclude(restored)
        return dict(function=label(self.fn), helper=label(self.nodes[core]), record=record,
                    fields=[a["attributes"]["name"] for a in selected], calls=len(sites),
                    separate=[a["attributes"]["name"] for a in args if a["id"] in separate],
                    sites=sites, forwardedSites=forwarded, retainedEntry=True)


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
