"""Move a checked statement interval and reconstruct the original graph before publication."""
from copy import deepcopy
import re

from refactor_ops import (arguments, checked_type, children, compound, descend, expressions,
                          index, invariant, label, links, one, ordinary, require)

HEADS = {"function", "then", "else", "unknown", "case", "loop"}
STATEMENTS = {"const", "var", "set", "return", "call", "if", "loop", "match", "break", "continue"}
KEYWORDS = {"조건": "if", "대조": "match", "반환": "return", "반복": "loop", "바꾸기": "set",
            "호출": "call", "중단": "break", "건너뜀": "continue"}
NUMBER = re.compile(r"[1-9]\d*(?:-[1-9]\d*)+")


def ref(uid):
    return ["ref", uid]


def interval(nodes, fn, selector, root):
    scope = list(descend(nodes, fn))
    local = {n["id"]: n for n in scope if n["kind"] in STATEMENTS}
    parents = {c["id"]: n for n in scope for c in n["children"]}

    def path(uid):
        if uid == fn["id"]:
            return root
        parent = parents[uid]
        key = next(e["positionKey"] for e in parent["children"] if e["id"] == uid)
        return path(parent["id"]) + "-" + key

    def resolve(s):
        if s in local:
            return s
        if NUMBER.fullmatch(s):
            head, *positions = s.split("-")
            require(root and head == root, f"E_RANGE {s} 번호가 선택한 함수에 속하지 않습니다.")
            n = fn
            for key in positions:
                edge = one((e for e in n["children"] if e["positionKey"] == key), s)
                n = nodes[edge["id"]]
            require(n["id"] in local, "E_RANGE 실행 문장으로 범위를 지정하세요.")
            return n["id"]
        if s in ("@first", "@last"):
            group = [i for i in children(nodes, fn) if i["id"] in local]
            require(group, "E_RANGE 실행 문장이 없습니다.")
            return group[0 if s == "@first" else -1]["id"]
        kind = KEYWORDS.get(s, s[1:] if s.startswith("@") else None)
        choices = [uid for uid, n in local.items()
                   if (kind and n["kind"] == kind) or
                   (n["kind"] in {"const", "var"} and n["attributes"]["name"] == s)]
        if root and len(choices) > 1:
            options = ", ".join(path(uid) for uid in choices[:8])
            if len(choices) > 8:
                options += " …"
            require(False, f"E_AMBIGUOUS {s} 후보가 {len(choices)}개입니다. 문장 번호로 지정하세요. {options}")
        return one(choices, s)

    ends = selector.split("..")
    require(1 <= len(ends) <= 2 and all(ends), "E_RANGE 첫문장..끝문장 형식으로 지정하세요.")
    first, last = resolve(ends[0]), resolve(ends[-1])
    parent = parents[first]
    require(parent["kind"] in HEADS and parent is parents[last],
            "E_RANGE 같은 본문에서 연속된 문장을 고르세요. 갈래 전체는 바깥 조건이나 대조를 선택하세요.")
    siblings = [edge["id"] for edge in parent["children"]]
    i, j = siblings.index(first), siblings.index(last)
    require(i <= j, "E_RANGE 시작 문장이 끝 문장보다 뒤에 있습니다.")
    return parent, siblings[:i], siblings[i:j+1], siblings[j+1:]


def closed(nodes, n):
    """Mirror the checked body's reachability rules in src/seed/control_paths.inc."""
    kind, a = n["kind"], n["attributes"]
    if kind in {"return", "break", "continue"}:
        return True
    if kind in {"if", "match"}:
        return all(closed(nodes, arm) for arm in children(nodes, n))
    if kind in {"then", "else", "unknown", "case"}:
        return bool(n["children"]) and closed(nodes, nodes[n["children"][-1]["id"]])
    if kind != "loop":
        return False
    jumps = {i["kind"] for i in descend(nodes, n) if i["attributes"].get("target") == n["id"]}
    mode = a["mode"]
    if "break" in jumps:
        return False
    if mode in ("while", "forever"):
        return mode == "forever" or a["test"] == ["boolean", True]
    if mode == "each":
        value = a["items"]
        enters = value[0] in ("list", "array") and bool(value[2])
    else:
        value = a["count"]
        enters = value[0] == "integer" and not value[1].startswith(("-", "0"))
    return bool(enters and n["children"] and "continue" not in jumps
                and closed(nodes, nodes[n["children"][-1]["id"]]))


def map_bindings(node, substitutions):
    attrs = node["attributes"]
    if node["kind"] == "set":
        attrs["target"] = substitutions.get(attrs["target"], attrs["target"])

    def replace(expr):
        if expr[0] == "ref":
            return ref(substitutions.get(expr[1], expr[1]))
        return expr
    expressions(node, replace)


class Flow:
    """Read-only boundary analysis shared by exploration and the editor."""

    def __init__(self, nodes, fn, selector, checked, root):
        self.old, self.fn = nodes, fn
        self.facts, self.selector = checked, selector
        self.parent, self.before, self.chosen, self.after = interval(
            self.old, self.fn, selector, root)
        self.inside = {n["id"]: n for uid in self.chosen for n in descend(self.old, self.old[uid])}
        self.ends = closed(self.old, self.old[self.chosen[-1]])
        self.result = one((n for n in children(self.old, self.fn) if n["kind"] == "output"),
                          "출력")["attributes"]["type"]
        self.reads, self.writes = {}, {}
        self.returns, self.propagates = [], False
        self.inspect()

    def binding_type(self, uid):
        a = self.old[uid]["attributes"]
        if "type" in a:
            return a["type"]
        return checked_type(self.old, self.facts.get(uid, {}))

    def inspect(self):
        # Assigning an outer variable counts as a capture, even when the assignment
        # is conditional and its right hand side does not read the old value.
        def inspect_expr(expr):
            ordinary(expr)
            if expr[0] == "propagate":
                self.propagates = True
            if expr[0] == "ref" and expr[1] not in self.inside:
                self.reads[expr[1]] = None
            return expr

        for uid, n in self.inside.items():
            k, a = n["kind"], n["attributes"]
            if k in ("break", "continue"):
                require(a["target"] in self.inside,
                        "E_JUMP 구간 밖 반복으로 이동합니다. 대상 반복을 포함해 분리하세요.")
            if k == "set" and a["target"] not in self.inside:
                self.reads[a["target"]] = self.writes[a["target"]] = None
            if k == "return":
                self.returns.append(uid)
            expressions(deepcopy(n), inspect_expr)

        used = set()
        def external(expr):
            if expr[0] == "ref":
                used.add(expr[1])
            return expr
        for n in descend(self.old, self.fn):
            if n["id"] not in self.inside:
                expressions(deepcopy(n), external)
                if n["kind"] == "set":
                    used.add(n["attributes"]["target"])
        for uid in self.inside.keys() & used:
            require(uid in self.chosen and self.old[uid]["kind"] in ("var", "const"),
                    "E_SCOPE 구간 밖에서 사용하는 이름의 범위를 유지할 수 없습니다.")
        self.escaping = [uid for uid in self.chosen if uid in used]
        self.outputs = [] if self.ends else [*self.writes, *self.escaping]
        self.types = {uid: self.binding_type(uid) for uid in [*self.reads, *self.escaping]}

    def summary(self):
        def names(ids):
            return [self.old[k]["attributes"]["name"] for k in ids]
        return dict(statements=len(self.inside), captured=names(self.reads), assigned=names(self.writes),
                    published=names(self.escaping), outputs=names(self.outputs),
                    returns=len(self.returns), propagates=self.propagates, terminal=self.ends)


class Block(Flow):
    def __init__(self, edit, selector, name, checked, root):
        self.edit, self.add, self.name = edit, edit.add, name
        self.nodes = edit.nodes
        old = index(edit.original)
        super().__init__(old, old[edit.fn["id"]], selector, checked, root)
        self.names = {n["attributes"].get("name") for n in self.old.values()} | {name}
        self.prepare()

    def fresh(self, hint):
        while hint in self.names:
            hint += "_"
        self.names.add(hint)
        return hint

    def prepare(self):
        self.bind, self.subs, self.initial = [], {}, []
        for uid in self.reads:
            attrs = self.old[uid]["attributes"]
            key = attrs["name"]
            param = self.add("input", dict(name=self.fresh("이전"+key) if uid in self.writes else key,
                                           type=self.types[uid]))
            self.bind.append([param, ref(uid)])
            if uid in self.writes:
                self.initial.append(self.add("var", dict(name=key, type=self.types[uid], value=ref(param))))
                self.subs[uid] = self.initial[-1]
            else:
                self.subs[uid] = param
        # Keep IDs of declarations still needed in the caller. Their original
        # calculations get new private locals, in exactly the old evaluation order.
        for uid in self.escaping:
            n = self.old[uid]
            self.subs[uid] = self.add(n["kind"], deepcopy(n["attributes"]))
        for uid in self.inside:
            map_bindings(self.nodes[self.subs.get(uid, uid)], self.subs)

    def pack_state(self):
        values = [ref(self.subs[uid]) for uid in self.outputs]
        self.fields = {}
        if not values:
            return "boolean", ["boolean", True]
        if len(values) == 1:
            return self.types[self.outputs[0]], values[0]
        for uid in self.outputs:
            name = self.old[uid]["attributes"]["name"]
            self.fields[uid] = self.add("field", dict(name=name, type=self.types[uid]))
        state = self.add("record", dict(name=self.fresh(self.name+"변경값")), self.fields.values())
        return ["record", state], ["record", state, [[k, v] for k, v in zip(self.fields.values(), values)]]

    def return_value(self, value):
        return self.add("return", {"value": value})

    def protocol(self):
        """A closed tail already has the right result. Otherwise explicitly
        distinguish an early return from fallthrough and from a propagated error."""
        self.mode, self.unwrap, self.final = "tail", False, []
        if self.ends:
            invariant(not self.after)
            return self.result
        normal, finish = self.pack_state()
        self.mode = "state" if self.outputs else "statement"
        if self.returns:
            if all(self.old[uid]["attributes"]["value"][:3] == ["variant", self.result, "err"]
                   for uid in self.returns):
                # A common guard: forward the same error type directly.
                self.mode = "guard"
            elif not self.outputs:
                self.mode = "optional"
                normal = compound("option", self.result)
                finish = ["variant", normal, "none"]
            else:
                # The private stop payload is a distinct nominal record. Even an
                # original success/none/error is preserved whole in its only field.
                self.mode = "branch"
                self.stop_field = self.add("field", dict(name="반환값", type=self.result))
                self.stop = self.add("record", dict(name=self.fresh(self.name+"조기반환")), [self.stop_field])
                normal = compound("result", normal, ["record", self.stop])
                finish = ["variant", normal, "ok", finish]

        self.unwrap = self.propagates or self.mode == "guard"
        outcome = normal
        if self.unwrap:
            outcome = compound("result", normal, arguments(self.result, "result")[1])
            finish = ["variant", outcome, "ok", finish]
        self.final.append(self.return_value(finish))
        for uid in self.returns:
            attrs = self.nodes[uid]["attributes"]
            value = attrs["value"]
            if self.mode == "guard":
                attrs["value"] = ["variant", outcome, "err", value[3]]
                continue
            if self.mode == "optional":
                tagged = ["variant", normal, "some", value]
            else:
                stopped = ["record", self.stop, [[self.stop_field, value]]]
                tagged = ["variant", normal, "err", stopped]
            attrs["value"] = ["variant", outcome, "ok", tagged] if self.unwrap else tagged
        return outcome

    def write_back(self, value):
        result = []
        if not self.outputs:
            if self.unwrap:
                return [self.add("const", dict(name=self.fresh("진행됨"), value=value))]
            return [self.add("call", dict(value=value))]
        if self.fields and value[0] != "ref":
            saved = self.add("const", dict(name=self.fresh("변경값"), value=value))
            result.append(saved)
            value = ref(saved)
        for uid in self.outputs:
            val = ["field", value, self.fields[uid]] if self.fields else value
            if uid in self.writes:
                result.append(self.add("set", dict(target=uid, value=val)))
            else:
                self.nodes[uid]["attributes"]["value"] = val
                result.append(uid)
        return result

    def splice(self, call):
        arg = ["propagate", call] if self.unwrap else call
        self.suffix = self.after
        if self.mode == "tail":
            return [self.return_value(arg)]
        if self.mode == "optional":
            out = self.add("case", dict(name=self.fresh("반환값"), pattern=["some"]))
            self.nodes[out]["children"] = links([self.return_value(ref(out))])
            other = self.add("case", dict(pattern=["none"]))
            return [self.add("match", dict(value=arg), [out, other])]
        if self.mode == "branch":
            out = self.add("case", dict(name=self.fresh("조기반환"), pattern=["err"]))
            self.nodes[out]["children"] = links([self.return_value(["field", ref(out), self.stop_field])])
            self.resume = self.add("case", dict(name=self.fresh("진행값"), pattern=["ok"]))
            self.nodes[self.resume]["children"] = links(self.write_back(ref(self.resume)) + self.after)
            self.suffix = []
            return [self.add("match", dict(value=arg), [out, self.resume])]
        return self.write_back(arg)

    def apply(self):
        outcome = self.protocol()
        output = self.add("output", dict(type=outcome))
        signature = [k for k, _ in self.bind] + [output]
        body = [self.subs.get(k, k) for k in self.chosen]
        self.helper = self.add("function", dict(name=self.name), signature + self.initial + body + self.final)
        self.call = ["call", self.helper, self.bind]
        self.replacement = self.splice(self.call)
        parent = self.nodes[self.parent["id"]]
        parent["children"] = links(self.before + self.replacement + self.suffix)
        self.verify()
        # A nearby final return can eliminate the entire state-transfer protocol.
        # Keep the user's exact selection. This suggestion has not been built.
        suggestion = None
        if (self.parent == self.fn and len(self.after) == 1 and self.old[self.after[0]]["kind"] == "return"
                and (self.mode in ("branch", "optional") or len(self.outputs) > 1)):
            suggestion = self.selector.split("..")[0] + "..@last"

        return dict(function=label(self.fn), helper=label(self.nodes[self.helper]), mode=self.mode,
                    selected=self.chosen, calls=1, helperId=self.helper, tailSuggestion=suggestion,
                    **self.summary())

    def verify_bridge(self):
        """Follow the generated call and pair every returned value with its original destination."""
        def ids(n):
            return [edge["id"] for edge in n["children"]]

        def value(n, kind):
            invariant(n["kind"] == kind)
            return n["attributes"].get("value")

        helper = children(self.nodes, self.nodes[self.helper])
        inputs = helper[:len(self.reads)]
        args = []
        for param, uid in zip(inputs, self.reads):
            invariant(param["kind"] == "input" and param["attributes"]["type"] == self.types[uid])
            args.append([param["id"], ref(uid)])
        expected = ["call", self.helper, args]
        invariant(self.call == expected)
        if self.unwrap:
            expected = ["propagate", expected]

        caller = ids(self.nodes[self.parent["id"]])
        tail = [] if self.mode == "branch" else self.after
        invariant(caller == self.before + self.replacement + tail)
        steps = [self.nodes[k] for k in self.replacement]
        if self.ends:
            invariant(len(steps) == 1 and value(steps[0], "return") == expected and not self.final)
            return

        invariant(len(self.final) == 1 and helper[-1]["id"] == self.final[0])
        result = value(helper[-1], "return")
        if self.unwrap:
            invariant(result[0] == "variant" and result[2] == "ok")
            result = result[3]
        if self.mode in ("optional", "branch"):
            invariant(len(steps) == 1 and value(steps[0], "match") == expected)
            cases = children(self.nodes, steps[0])
            tags = ["some", "none"] if self.mode == "optional" else ["err", "ok"]
            invariant([n["attributes"]["pattern"] for n in cases] == [[tag] for tag in tags])
            stop, resume = cases
            returns = children(self.nodes, stop)
            invariant(len(returns) == 1)
            stop_value = value(returns[0], "return")
            if self.mode == "optional":
                invariant(not ids(resume) and stop_value == ref(stop["id"]))
                invariant(result[0] == "variant" and result[2:] == ["none"])
                return
            invariant(stop_value == ["field", ref(stop["id"]), self.stop_field])
            invariant(result[0] == "variant" and result[2] == "ok")
            expected, result = ref(resume["id"]), result[3]
            invariant(ids(resume)[len(self.outputs):] == self.after)
            steps = children(self.nodes, resume)[:len(self.outputs)]

        if not self.outputs:
            invariant(result == ["boolean", True] and len(steps) == 1)
            invariant(value(steps[0], "const" if self.unwrap else "call") == expected)
            return
        if len(self.outputs) > 1:
            if self.mode != "branch":
                invariant(steps and value(steps[0], "const") == expected)
                expected = ref(steps.pop(0)["id"])
            invariant(result[0] == "record" and len(result[2]) == len(self.outputs))
            invariant(ids(self.nodes[result[1]]) == [k for k, _ in result[2]])
        invariant(len(steps) == len(self.outputs))
        for i, (uid, step) in enumerate(zip(self.outputs, steps)):
            field, actual = result[2][i] if len(steps) > 1 else (None, result)
            invariant(actual == ref(self.subs[uid]))
            if uid in self.writes:
                invariant(step["kind"] == "set" and step["attributes"]["target"] == uid)
            else:
                invariant(step["id"] == uid and step["kind"] == self.old[uid]["kind"])
                original = deepcopy(step)
                original["attributes"]["value"] = self.old[uid]["attributes"]["value"]
                invariant(original == self.old[uid])
            invariant(step["attributes"]["value"] == (["field", expected, field] if field else expected))

    def verify(self):
        """Reconstruct all old declarations, ordered edges, reads and write targets by ID."""
        self.verify_bridge()
        inv = {dest: uid for uid, dest in self.subs.items()}
        formals = {p: v[1] for p, v in self.call[2]}
        invariant(len(inv) == len(self.subs) and len(formals) == len(self.reads))
        for uid in self.reads:
            actual = self.subs[uid]
            if uid in self.writes:
                initial = self.nodes[actual]["attributes"]["value"]
                invariant(initial[0] == "ref")
                actual = initial[1]
            invariant(formals.get(actual) == uid)
        start = len(self.bind) + 1 + len(self.initial)
        edges = self.nodes[self.helper]["children"][start:]
        if self.final:
            invariant(edges[-1]["id"] == self.final[0])
            edges = edges[:-1]
        invariant([inv.get(e["id"], e["id"]) for e in edges] == self.chosen)

        restored = deepcopy(self.nodes)
        restored[self.parent["id"]]["children"] = self.parent["children"]
        for uid in self.inside:
            source = restored[self.subs.get(uid, uid)]
            n = restored[uid] = dict(source, id=uid)
            if n["kind"] == "return" and self.mode != "tail":
                value = n["attributes"]["value"]
                if self.mode == "guard":
                    invariant(value[0] == "variant" and value[2] == "err")
                    value = ["variant", self.result, "err", value[3]]
                else:
                    if self.unwrap:
                        invariant(value[0] == "variant" and value[2] == "ok")
                        value = value[3]
                    if self.mode == "optional":
                        invariant(value[0] == "variant" and value[2] == "some")
                        value = value[3]
                    else:
                        invariant(value[0] == "variant" and value[2] == "err")
                        payload = value[3]
                        invariant(payload[:2] == ["record", self.stop] and len(payload[2]) == 1
                                  and payload[2][0][0] == self.stop_field)
                        value = payload[2][0][1]
                n["attributes"]["value"] = value
            map_bindings(n, inv)
        self.edit.conclude(restored)
