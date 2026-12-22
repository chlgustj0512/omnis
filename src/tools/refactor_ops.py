"""Structure-preserving operations on compiler-checked ONS documents."""
from collections import deque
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


def rewrite(value, visit, *, launch=None, launched=False):
    # ONS expressions, argument lists and bindings are arrays. Do not visit
    # extension objects, untyped strings, declaration attributes or raw UUIDs.
    if not isinstance(value, list):
        return value
    if launch is None:
        parts = [rewrite(v, visit) for v in value]
    else:
        # The first operand of a start is a task entry, not an ordinary call.
        # Its arguments and budget can themselves contain ordinary calls.
        starts = value and value[0] in ("task.start", "task.scope", "task.cleanup")
        parts = [rewrite(v, visit, launch=launch, launched=bool(starts and i == 1))
                 for i, v in enumerate(value)]
    if launched:
        invariant(parts and parts[0] == "call")
        return launch(parts)
    return visit(parts) if parts and isinstance(parts[0], str) else parts


def expressions(node, visit, *, launch=None):
    attrs = node["attributes"]
    for key in ("value", "test", "items", "count"):
        if key in attrs:
            attrs[key] = rewrite(attrs[key], visit, launch=launch)


def expressions_in(nodes, n):
    for row in descend(nodes, n):
        items = []
        def visit(e):
            items.append(e)
            return e
        expressions(deepcopy(row), visit)
        yield row, items


def unused_inputs(nodes, fn):
    """Look for actual reads, including unexecuted branches, by declaration ID."""
    used = set()

    def note(expr):
        if expr[0] == "ref":
            used.add(expr[1])
        return expr

    for node in descend(nodes, fn):
        if node["kind"] == "set":
            used.add(node["attributes"]["target"])
        expressions(deepcopy(node), note)
    return [n["attributes"]["name"] for n in children(nodes, fn)
            if n["kind"] == "input" and n["id"] not in used]


def has_effect_primitive(doc):
    def contains(value):
        if isinstance(value, list):
            return any(contains(v) for v in value)
        return isinstance(value, str) and value.startswith(("file.", "task.", "channel."))

    return any(contains(v) for n in doc["nodes"] for v in n["attributes"].values())


def ordinary(expr):
    # These inspect bytes already in the argument. They take no file handle
    # and never read from the host (IR_CHUNK_LENGTH, IR_CHUNK_AT).
    if expr[0] in ("file.chunk_length", "file.chunk_at"):
        return expr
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

    def new_id(self, kind):
        return str(uuid.uuid4())

    def add(self, kind, attrs, ids=()):
        uid = self.new_id(kind)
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

    def inferred_type(self, node, checked_types):
        return checked_type(self.nodes, checked_types.get(node["id"], {}))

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
            return self.inferred_type(node, checked_types)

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

    def reorder(self, order):
        """Move only input declaration edges. Calls and reads already use IDs."""
        args = [n for n in children(self.nodes, self.fn) if n["kind"] == "input"]
        names = [n["attributes"]["name"] for n in args]
        require(order and sorted(names) == sorted(order) and names != order,
                "E_SIGNATURE 기존 입력을 한 번씩 다른 순서로 지정하세요. " + ", ".join(names))
        require(not self.doc["extensions"], "E_EXTENSION 확장 정보가 입력 순서에 의존하는지 확인할 수 없습니다.")
        uid = self.fn["id"]
        sites, launches = [], []
        callers, starters = [], []

        def note(expr, log):
            if expr[:2] == ["call", uid]:
                log.append(node["id"])
            return expr

        for key in self.original["roots"]:
            owner = self.nodes[key]
            if owner["kind"] != "function":
                continue
            ordinary, spawned = len(sites), len(launches)
            for node in descend(self.nodes, owner):
                expressions(node, lambda expr: note(expr, sites), launch=lambda expr: note(expr, launches))
            if len(sites) > ordinary:
                callers.append(key)
            if len(launches) > spawned:
                starters.append(key)

        # Keep the position keys (including non-consecutive keys) at their
        # original positions. No changes to argument evaluation order.
        ids = [n["id"] for n in args]
        for i, name in enumerate(order):
            self.fn["children"][i]["id"] = ids[names.index(name)]
        return dict(function=label(self.fn), functionId=uid, inputs=names, order=order,
                    inputIds=ids, orderedIds=[edge["id"] for edge in self.fn["children"][:len(names)]],
                    calls=0, callerIds=callers, launchCallerIds=starters, launchSites=launches,
                    namedSites=sites, retainedEntry=True)

    def signature(self, impl, order=None, drop=None):
        """Change the implementation's inputs without changing the old entry."""
        args = [n for n in children(self.nodes, self.fn) if n["kind"] == "input"]
        by_name = {n["attributes"]["name"]: n for n in args}
        drop = drop or []
        require(len(set(drop)) == len(drop) and set(drop) <= by_name.keys(),
                "E_SIGNATURE 뺄 입력은 기존 이름으로 한 번씩만 지정하세요.")
        remaining = [name for name in by_name if name not in drop]
        if order is None:
            order = remaining
        require(sorted(order) == sorted(remaining),
                "E_SIGNATURE 남길 입력을 모두 한 번씩 지정하세요. 남길 입력  " + ", ".join(remaining))
        require(order != list(by_name), "E_SIGNATURE 입력 구성에 변화가 없습니다.")
        used = set(drop) - set(unused_inputs(self.nodes, self.fn)) if drop else set()
        require(not used, "E_USED 본문에서 쓰는 입력은 뺄 수 없습니다. " + ", ".join(sorted(used)))

        slots = {by_name[name]["id"]: self.add("input", deepcopy(by_name[name]["attributes"]))
                 for name in order}
        reads = {k: ["ref", v] for k, v in slots.items()}
        reverse = {v: k for k, v in slots.items()}
        removed = deque()

        def pack(pairs, *, entry=False):
            # Argument expressions run in written order. An unused result does
            # not imply that computing it is unobservable (e.g. propagation).
            omitted = [(i, k, v) for i, (k, v) in enumerate(pairs) if k not in slots]
            if any(v[0] not in ("ref", "integer", "text", "boolean") for _, _, v in omitted):
                return None
            if drop:
                removed.append(omitted)
            return [[slots[k], v] for k, v in pairs if k in slots]

        def unpack(pairs):
            # Both traversals are postorder. Removed leaves contain no calls.
            original = [[reverse[k], v] for k, v in pairs]
            if not drop:
                return original
            invariant(removed)
            for i, k, value in removed.popleft():
                invariant(k not in slots and i <= len(original))
                # A recursive call can pass a retained input in a dropped slot.
                # That leaf was remapped before packing but never visited by undo.
                original.insert(i, [k, unread(value)])
            return original

        def unread(expr):
            if expr[0] == "ref" and expr[1] in reverse:
                return ["ref", reverse[expr[1]]]
            return expr

        info = self.adapt(impl, args, list(slots.values()), reads, pack, unpack, unread, protect_inputs=True)
        invariant(not removed)
        invariant([self.nodes[k]["attributes"] for k in slots.values()]
                  == [by_name[name]["attributes"] for name in order])
        return dict(info, inputs=list(by_name), order=order, dropped=drop)

    def bundle(self, record, impl, fields=None):
        """Group selected inputs. Retain the public entry and argument order at every site."""
        parts = children(self.nodes, self.fn)
        args = [n for n in parts if n["kind"] == "input"]
        require(len(args) >= 2, "E_INPUTS 묶을 입력이 두 개 이상 필요합니다.")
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
        reads = {k: ["field", ["ref", formal], v] for k, v in members.items()}
        reads.update({k: ["ref", v] for k, v in separate.items()})

        def pack(pairs, *, entry=False):
            positions = [i for i, (k, _) in enumerate(pairs) if k in members]
            invariant(len(positions) == len(members))
            # Moving a non-adjacent expression earlier may change which error is observed.
            if not entry and positions[-1] - positions[0] + 1 != len(positions):
                return None
            values = [[members[k], v] for k, v in pairs if k in members]
            packed = []
            placed = False
            for k, v in pairs:
                if k in separate:
                    packed.append([separate[k], v])
                elif not placed:
                    packed.append([formal, ["record", shape, values]])
                    placed = True
            return packed

        reverse = {v: k for k, v in members.items()}
        plain = {v: k for k, v in separate.items()}

        def unread(expr):
            if expr[:2] == ["field", ["ref", formal]]:
                return ["ref", reverse[expr[2]]]
            if expr[0] == "ref" and expr[1] in plain:
                return ["ref", plain[expr[1]]]
            return expr

        def unpack(pairs):
            original = []
            for k, value in pairs:
                if k == formal:
                    invariant(value[:2] == ["record", shape])
                    original.extend([reverse[field], v] for field, v in value[2])
                else:
                    original.append([plain[k], value])
            return original

        info = self.adapt(impl, args, signature, reads, pack, unpack, unread, protect_inputs=True)
        return dict(info, record=record, fields=[a["attributes"]["name"] for a in selected],
                    separate=[a["attributes"]["name"] for a in args if a["id"] in separate])

    def adapt(self, impl, args, signature, reads, pack, unpack, unread, *, protect_inputs=False):
        """Share entry, caller migration and inverse check across input changes."""
        original = self.fn["id"]
        parts = children(self.nodes, self.fn)
        output = parts[len(args)]
        invariant(output["kind"] == "output")
        start = len(args) + 1
        result = self.add("output", deepcopy(output["attributes"]))
        core = self.add("function", dict(name=impl), signature + [result] + [n["id"] for n in parts[start:]])
        arg_ids = [a["id"] for a in args]
        old_keys, new_keys = set(arg_ids), set(signature)
        sites, forwarded = [], []

        def retarget(expr):
            if expr[:2] != ["call", original]:
                return via_inputs(expr, reads)
            pairs = expr[2]
            invariant(len(pairs) == len(args) and {k for k, _ in pairs} == old_keys)
            packed = pack(pairs)
            if packed is None:
                forwarded.append(node["id"])
                return expr
            sites.append(node["id"])
            return ["call", core, packed]

        launches = []

        def launch(expr):
            if expr[:2] == ["call", original]:
                launches.append(node["id"])
                forwarded.append(node["id"])
            return expr

        for node in self.original["nodes"]:
            expressions(self.nodes[node["id"]], retarget, launch=launch if protect_inputs else None)

        # The entry receives fully evaluated values. It only reads its own inputs.
        passed = pack([[k, ["ref", k]] for k in arg_ids], entry=True)
        invariant(passed is not None)
        wrapper = self.add("return", dict(value=["call", core, passed]))
        prefix = self.fn["children"][:start]
        self.fn["children"] = prefix + [{"id": wrapper, "positionKey": str(int(prefix[-1]["positionKey"]) + 1)}]

        def undo(expr):
            if expr[:2] == ["call", core]:
                invariant(len(expr[2]) == len(signature) and {k for k, _ in expr[2]} == new_keys)
                return ["call", original, unpack(expr[2])]
            return unread(expr)

        restored = deepcopy(self.nodes)
        for uid, node in restored.items():
            if uid not in self.new or uid == wrapper:
                expressions(node, undo)
        delegated = restored[wrapper]["attributes"]["value"]
        # A record may gather nonadjacent reads here. Every original binding must match.
        invariant(delegated[:2] == ["call", original] and len(delegated[2]) == len(arg_ids)
                  and dict(delegated[2]) == {k: ["ref", k] for k in arg_ids})
        body = restored[core]["children"]
        old = index(self.original)
        edges = old[original]["children"][start:]
        invariant([c["id"] for c in body] == signature + [result] + [c["id"] for c in edges])
        restored[original]["children"] = prefix + edges
        self.conclude(restored)
        # Bind the inverse proof to the exact document handed to the writer.
        if protect_inputs:
            self.input_digest = sha256(serialize(self.doc)).hexdigest()
        # Count every call but list its original enclosing function only once.
        # A single statement can contain several nested calls.
        changed, kept, started = set(sites), set(forwarded), set(launches)
        callers, unchanged, starters = [], [], []
        for key in self.original["roots"]:
            owner = old[key]
            if owner["kind"] != "function":
                continue
            ids = {n["id"] for n in descend(old, owner)}
            if changed.intersection(ids):
                callers.append(key)
            if kept.intersection(ids):
                unchanged.append(label(owner))
            if started.intersection(ids):
                starters.append(key)
        extra = dict(functionId=original, helperId=core, launchSites=launches,
                     launchCallerIds=starters) if protect_inputs else {}
        return dict(function=label(self.fn), helper=label(self.nodes[core]), calls=len(sites), **extra,
                    callerIds=callers, callers=[label(old[k]) for k in callers], forwardedCallers=unchanged,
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
