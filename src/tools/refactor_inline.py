"""Expand checked function calls while preserving written order and control flow."""
from copy import deepcopy

from refactor_block import interval, map_bindings, ref
from refactor_ops import (children, descend, expressions, function, index, invariant,
                          label, links, ordinary, require, rewrite, via_inputs)


def get(value, path):
    for key in path:
        value = value[key]
    return value


def put(value, path, replacement):
    get(value, path[:-1])[path[-1]] = replacement


def operands(expr):
    """Paths to evaluated children only, in the order used by seed/core_ir.inc."""
    op = ordinary(expr)[0]
    if op in ("call", "record", "copy"):
        if op == "copy":
            yield (1,)
        for i in range(len(expr[2])):
            yield (2, i, 1)
    elif op in ("array", "list"):
        for i in range(len(expr[2])):
            yield (2, i)
    else:
        # Nominal types can themselves be lists. Never descend into their IDs.
        first = 3 if op in ("machine", "variant") else 2 if op == "array.from_list" else 1
        for i in range(first, len(expr)):
            if isinstance(expr[i], list):
                yield (i,)


def paths(expr, uid, path):
    for edge in operands(expr):
        yield from paths(get(expr, edge), uid, path + edge)
    if expr[:2] == ["call", uid]:
        yield path


def predecessors(attrs, path):
    """An expression moved to a statement cannot overtake a prior operand."""
    require(path[0] != "test", "E_ORDER 매번 실행하는 반복 조건을 반복 밖으로 옮길 수 없습니다.")
    current = (path[0],)
    while current != path:
        expr = get(attrs, current)
        for edge in operands(expr):
            branch = current + edge
            if branch == path[:len(branch)]:
                require(not (expr[0] == "binary" and expr[1] in ("and", "or") and edge == (3,)),
                        "E_ORDER 조건에 따라 건너뛰는 계산을 앞으로 옮길 수 없습니다.")
                current = branch
                break
            yield branch
        else:
            invariant(False)


def atom(value):
    return value[0] in ("ref", "integer", "text", "boolean")


def calls(node):
    result = []

    def visit(expr):
        if expr[0] == "call":
            result.append(expr[1])
        return expr

    expressions(deepcopy(node), visit)
    return result


def call_index(doc, nodes, target):
    """Shared by the read-only caller list and the transformation."""
    sites, graph = {}, {}
    for uid in sorted(doc["roots"], key=lambda k: label(nodes[k])):
        fn = nodes[uid]
        if fn["kind"] != "function":
            continue
        graph[uid] = set()
        for node in descend(nodes, fn):
            targets = calls(node)
            graph[uid].update(targets)
            if target in targets:
                sites.setdefault(uid, {})[node["id"]] = targets.count(target)
    return sites, graph


def resolve_caller(doc, fn, caller):
    # An explicitly qualified caller uses a module in this same package.
    module, sep, name = caller.rpartition("::")
    return function(doc, name, module if sep else fn["attributes"].get("module"))


def rekey(nodes, moved):
    """Only declaration edges, reads and control targets carry these local IDs."""
    result = {}
    for node in nodes.values():
        uid = node["id"] = moved.get(node["id"], node["id"])
        invariant(uid not in result)
        result[uid] = node
        for edge in node["children"]:
            edge["id"] = moved.get(edge["id"], edge["id"])
        map_bindings(node, moved)
        if node["kind"] in ("break", "continue"):
            attrs = node["attributes"]
            attrs["target"] = moved.get(attrs["target"], attrs["target"])
    return result


class Inline:
    def __init__(self, edit):
        self.edit = edit
        self.old = index(edit.original)
        self.nodes = edit.nodes
        self.uid = edit.fn["id"]
        self.fn = self.old[self.uid]
        parts = children(self.old, self.fn)
        self.inputs = {n["id"]: n["attributes"] for n in parts if n["kind"] == "input"}
        self.body = parts[len(self.inputs)+1:]
        self.locals = [n for root in self.body for n in descend(self.old, root)]
        self.returns = [n for n in self.locals if n["kind"] == "return"]
        require(self.returns, "E_RETURN 반환이 없는 함수는 합칠 수 없습니다.")
        self.tail_only = len(self.returns) != 1 or self.body[-1]["kind"] != "return"

        def check(expr):
            ordinary(expr)
            if expr[0] == "propagate":
                self.tail_only = True
            return expr

        for n in self.locals:
            expressions(deepcopy(n), check)
        self.parents = {e["id"]: uid for uid, n in self.old.items() for e in n["children"]}
        self.root_names = {self.old[k]["attributes"]["name"] for k in edit.original["roots"]}
        self.steps = []

    def fresh(self, name):
        base = name
        number = self.counters.get(base, 0)
        while name in self.names:
            number += 1
            name = base + str(number)
        self.counters[base] = number
        self.names.add(name)
        return name

    def plan(self, caller, selector, root):
        candidates, graph = call_index(self.edit.original, self.old, self.uid)

        seen, todo = set(), list(graph[self.uid])
        while todo:
            uid = todo.pop()
            require(uid != self.uid, "E_RECURSIVE 자신을 직접 또는 간접 호출하는 함수는 합칠 수 없습니다.")
            if uid not in seen:
                seen.add(uid)
                todo.extend(graph[uid] - seen)

        if caller == "@all":
            require(not selector, "E_SCOPE 문장을 고르려면 호출하는 함수 하나를 지정하세요.")
        else:
            owner = resolve_caller(self.edit.original, self.fn, caller)
            chosen = candidates.get(owner["id"], {})
            if selector:
                require(".." not in selector, "E_RANGE 합칠 호출이 있는 한 문장을 지정하세요.")
                _, _, ids, _ = interval(self.old, owner, selector, root)
                chosen = {uid: chosen[uid] for uid in ids if uid in chosen}
            candidates = {owner["id"]: chosen} if chosen else {}

        require(candidates, "E_CALL 선택한 범위에 이 함수를 부르는 곳이 없습니다.")
        plan = {}
        for owner, sites in candidates.items():
            plan[owner] = []
            for uid, expected in sites.items():
                n = self.old[uid]
                items = [path for key in ("value", "test", "items", "count") if key in n["attributes"]
                         for path in paths(n["attributes"][key], self.uid, (key,))]
                invariant(len(items) == expected)
                plan[owner].extend((uid, p) for p in items)
        return plan

    def apply(self, caller, selector=None, root=None, remove=False, tail_origin=None):
        plan = self.plan(caller, selector, root)
        for owner, sites in plan.items():
            # Fresh package IDs can change root order between preview and saving.
            # Only declarations visible in this caller constrain its new names.
            self.names = self.root_names.copy()
            self.names.update(n["attributes"].get("name") for n in descend(self.old, self.old[owner]))
            self.counters = {}
            for site, path in sites:
                step = Expansion(self, site, path)
                step.apply()
                self.steps.append(step)

        self.verify()
        remaining = sum(calls(n).count(self.uid) for n in self.nodes.values())
        removed, reused = [], []
        if remove:
            require(self.fn["attributes"].get("visibility") in ("package", "module"),
                    "E_ENTRY 외부에서 부를 수 있는 함수는 유지해야 합니다.")
            require(not remaining, f"E_CALL 다른 곳의 호출 {remaining}개가 남아 있습니다.")
            require(not self.edit.doc["extensions"], "E_EXTENSION 확장 정보의 참조는 확인할 수 없습니다.")
            removed, reused = self.retire(tail_origin)
        return dict(function=label(self.fn), callers=[label(self.old[k]) for k in plan],
                    callerIds=list(plan), sites=[s.site for s in self.steps], calls=len(self.steps), remaining=remaining,
                    retainedEntry=not remove, removedIds=removed, reusedIds=reused,
                    bindings=sum(len(s.bindings) for s in self.steps),
                    tails=sum(s.tail for s in self.steps))

    def retire(self, tail_origin):
        # A unique destination is a move. With several copies no single one can
        # own the old local ID. Preserve the caller statement in either case,
        # unless the preceding tail extraction just created it as a bridge.
        moved = {}
        if len(self.steps) == 1:
            step = self.steps[0]
            moved = {new: old for old, new in step.ids.items() if new in self.edit.new}
            if self.uid == tail_origin:
                invariant(step.before["kind"] == "return" and step.path == ("value",))
                moved[step.site] = self.returns[-1]["id"]
        self.edit.doc["roots"].remove(self.uid)
        for node in descend(self.old, self.fn):
            invariant(self.nodes.pop(node["id"]) == node)
        if moved:
            before = deepcopy(self.nodes)
            renamed = rekey(self.nodes, moved)
            undo = {v: k for k, v in moved.items()}
            invariant(len(undo) == len(moved) and rekey(deepcopy(renamed), undo) == before)
            self.nodes.clear()
            self.nodes.update(renamed)
            self.edit.new.difference_update(moved)
        self.edit.doc["nodes"] = list(self.nodes.values())
        return sorted(self.old.keys() - self.nodes.keys()), list(moved.values())

    def verify(self):
        restored = deepcopy(self.nodes)
        for step in reversed(self.steps):
            step.undo(restored)
        invariant(not (restored.keys() & self.edit.new))
        self.edit.conclude(restored)


class Expansion:
    """One original call. Undo in reverse order even for nested calls in a single statement."""
    def __init__(self, job, site, path):
        self.job, self.site, self.path = job, site, path
        self.parent = job.parents[site]
        self.before = deepcopy(job.nodes[site])
        self.call = get(self.before["attributes"], path)
        invariant(self.call[:2] == ["call", job.uid])
        self.tail = job.tail_only
        require(not self.tail or (self.before["kind"] == "return" and path == ("value",)),
                "E_RETURN 조기 반환이나 실패 전파가 있는 함수는 호출 결과 전체를 바로 반환할 때만 합칠 수 있습니다.")
        self.copied = job.locals if self.tail else job.locals[:-1]
        self.before_links = None
        self.bindings, self.ids = [], {}

    def bind(self, value, hint, typ=None):
        attrs = dict(name=self.job.fresh(hint), value=deepcopy(value))
        if typ is not None:
            attrs["type"] = deepcopy(typ)
        uid = self.job.edit.add("const", attrs)
        self.bindings.append(uid)
        return ref(uid)

    def earlier(self):
        # A single expression with inert arguments stays exactly where it was,
        # including on the right of short-circuit tests and in loop conditions.
        if self.copied or any(not atom(v) for _, v in self.call[2]):
            for path in predecessors(self.before["attributes"], self.path):
                if not atom(get(self.before["attributes"], path)):
                    yield path

    def apply(self):
        job, nodes = self.job, self.job.nodes
        target = nodes[self.site]
        attrs = target["attributes"]
        for path in self.earlier():
            put(attrs, path, self.bind(get(attrs, path), "앞계산"))

        reads = {}
        for key, value in self.call[2]:
            formal = job.inputs[key]
            reads[key] = value if atom(value) else self.bind(value, formal["name"], formal["type"])
        invariant(reads.keys() == job.inputs.keys() and len(reads) == len(self.call[2]))
        last = job.returns[-1]["id"]
        for n in self.copied:
            uid = n["id"]
            copied = self.site if uid == last else job.edit.add(n["kind"], {})
            self.ids[uid] = copied
            reads[uid] = ref(copied)

        for n in self.copied:
            node = nodes[self.ids[n["id"]]]
            data = node["attributes"] = deepcopy(n["attributes"])
            if "name" in data:
                data["name"] = job.fresh(data["name"])
            if "target" in data:
                data["target"] = self.ids[data["target"]]
            expressions(node, lambda e: via_inputs(e, reads))
            node["children"] = [dict(c, id=self.ids[c["id"]]) for c in n["children"]]

        if not self.tail:
            value = job.returns[-1]["attributes"]["value"]
            put(attrs, self.path, rewrite(value, lambda e: via_inputs(e, reads)))
            if target["kind"] == "call" and self.path == ("value",) and attrs["value"][0] != "call":
                target["kind"] = "const"
                attrs["name"] = job.fresh("사용하지않는값")

        if self.bindings or self.copied:
            owner = nodes[self.parent]
            self.before_links = owner["children"]
            ids = [edge["id"] for edge in self.before_links]
            at = ids.index(self.site)
            body = [self.ids[n["id"]] for n in job.body if n["id"] in self.ids]
            ids[at:at+1] = self.bindings + body + ([] if self.tail else [self.site])
            owner["children"] = links(ids)

    def undo(self, restored):
        """Check scope, order, once-only bindings, local writes, jumps and the original call."""
        job = self.job
        if self.before_links is not None:
            parent = restored[self.parent]
            actual = [c["id"] for c in parent["children"]]
            previous = [c["id"] for c in self.before_links]
            start = previous.index(self.site)
            batch = self.bindings + [self.ids[n["id"]] for n in (job.body if self.tail else job.body[:-1])]
            end = start + len(batch)
            invariant(actual[start:end] == batch)
            actual[start:end] = [self.site] if self.tail else []
            invariant(actual == previous)
            parent["children"] = self.before_links

        saved = iter(self.bindings)
        def original_value(value, typ=None):
            if atom(value):
                return value
            uid = next(saved, None)
            invariant(uid is not None and uid in job.edit.new)
            node = restored.pop(uid)
            data = node["attributes"]
            invariant(node["kind"] == "const" and not node["children"] and data.get("type") == typ
                      and data["value"] == value)
            return ref(uid)

        expected = deepcopy(self.before)
        attrs = expected["attributes"]
        for path in self.earlier():
            put(attrs, path, original_value(get(attrs, path)))
        values = {k: original_value(value, job.inputs[k]["type"]) for k, value in self.call[2]}
        invariant(next(saved, None) is None)
        values.update({k: ref(v) for k, v in self.ids.items()})

        def mapped(expr):
            return values[expr[1]] if expr[0] == "ref" else expr

        for src in self.copied:
            uid = self.ids[src["id"]]
            clone = restored.pop(uid)
            original = deepcopy(src)
            original["id"] = uid
            for edge in original["children"]:
                edge["id"] = self.ids[edge["id"]]
            data = original["attributes"]
            if "name" in data:
                data["name"] = clone["attributes"]["name"]
            if "target" in data:
                data["target"] = self.ids[data["target"]]
            expressions(original, mapped)
            invariant(original == clone)

        if not self.tail:
            put(attrs, self.path, rewrite(job.returns[-1]["attributes"]["value"], mapped))
            if expected["kind"] == "call" and self.path == ("value",) and attrs["value"][0] != "call":
                expected["kind"] = "const"
                attrs["name"] = restored[self.site]["attributes"]["name"]
            invariant(restored[self.site] == expected)
        restored[self.site] = deepcopy(self.before)
