"""Map predicates over typed public examples to the existing verified scalar editor.

The host chooses a representation and supplies the writable function identities.
Only public examples participate. There is no expected result or trial metadata here.
"""
import json
from pathlib import Path
import operator

from aim_review import AimReview, Reject, require, encoded, fingerprint, spelling

IMAGE = "2b7cf5001b4900cdb3ee5bc785363a7c23fdfafb012193eeba6874e8f27cb23e"
CURRENT_IMAGE = "80520cfa0ac482ca09650c79c4afe5127ffadaa35071d34b54adaaeaacdcca5d"
OPS = {"=":operator.eq, "!=":operator.ne, ">=":operator.ge, ">":operator.gt,
       "<=":operator.le, "<":operator.lt}


def public_settings(package):
    """One optional project policy. The caller pins the original revision independently."""
    return frozenset(n["id"] for n in json.loads(Path(package).read_bytes())["nodes"]
                     if n["kind"] == "function" and n["attributes"].get("module")
                     and n["attributes"].get("visibility") == "public")


def locate(session, image, values, op, bound):
    require(op in OPS, "E_FILTER_OPERATOR")
    numbers = [spelling("integer", x) for x in values]
    limit = spelling("integer", bound)
    # Never paste a free-form string into an expression. These tokens have been
    # checked as canonical integers. Do not round-trip through floating point.
    vector = "[" + ",".join(numbers) + "]"
    require(len(vector) + len(limit) <= 24000, "E_FILTER_SIZE")
    pinned = fingerprint(image)
    require(pinned in (IMAGE, CURRENT_IMAGE), "E_FILTER_IMAGE")
    answer = session.run("run", image, "조건선택::위치", "--arg", vector,
                         "--arg", encoded(op), "--arg", limit)
    require(fingerprint(image) == pinned and answer.startswith("성공(") and answer.endswith(")"),
            "E_FILTER_IMAGE")
    found = json.loads(answer[3:-1])
    expected = [i for i, v in enumerate(numbers, 1) if OPS[op](int(v), int(limit))]
    require(type(found) is list and all(type(i) is int for i in found) and found == expected,
            "E_FILTER_RESULT")
    return found


class WhereReview(AimReview):
    def __init__(self, *args, image, by_condition, writable):
        super().__init__(*args)
        require(type(by_condition) is bool, "E_FILTER_MODE")
        self.image = Path(image).resolve(strict=True)
        self.by_condition = by_condition
        self.writable = frozenset(writable)
        self.engine.current()
        self.nodes = {n["id"]:n for n in json.loads(self.engine.path.read_bytes())["nodes"]}
        require(self.writable and all(self.nodes.get(i, {}).get("kind") == "function"
                                     for i in self.writable), "E_FILTER_POLICY")
        self.engine.current()
        self.expansions = []

    def _permitted(self, site):
        return self.engine.known[site - 1]["owner"]["id"] in self.writable

    def _listing(self):
        data = super()._listing()
        data["위치열"].append("편집가능")
        for item in data["위치"]:
            item.append(self._permitted(item[0]))
        data["계약"] = "편집가능이 true인 위치 중 요청한 기능만 변경. 나머지 설정과 동작은 유지."
        return data

    def schema(self):
        root = super().schema()
        if not self.by_condition:
            return root
        for branch in root["oneOf"]:
            props = branch["properties"]
            if "goals" not in props:
                continue
            entries = list(dict.fromkeys(s["entry"] for s in self.engine.first["results"]))
            fields = dict(entry=dict(type="string", enum=entries),
                          op=dict(type="string", enum=list(OPS)), bound=dict(type="string"),
                          value=dict(type="string"))
            props["goals"]["items"] = dict(type="object", properties=fields,
                                            required=list(fields), additionalProperties=False)
        return root

    def _expand(self, goal):
        batch = [(i,r) for i,r in enumerate(self.engine.first["results"], 1)
                 if r["entry"] == goal["entry"]]
        identities = {r["id"] for _,r in batch}
        require(len(identities) == 1, "E_FILTER_ENTRY")
        node = self.nodes[next(iter(identities))]
        children = [self.nodes[c["id"]] for c in node["children"]]
        types = [n["attributes"]["type"] for n in children if n["kind"] == "input"]
        require(types == ["integer"] and all(len(r["args"]) == 1 for _,r in batch), "E_FILTER_TYPE")
        hits = locate(self.engine, self.image, [r["args"][0] for _,r in batch],
                      goal["op"], goal["bound"])
        require(hits, "E_FILTER_EMPTY")
        return dict(cases=[batch[j-1][0] for j in hits], value=goal["value"])

    def _seek(self, goals):
        expanded = [self._expand(g) for g in goals] if self.by_condition else goals
        self.expansions.append(expanded)
        answer = super()._seek(expanded)
        answer["선택예시"] = [g["cases"][:] for g in expanded]
        return answer

    def _singles(self, wanted):
        return [c for c in super()._singles(wanted) if self._permitted(c[0]["site"])]

    def _evaluate(self, edits, mode):
        require(all(self._permitted(c["site"]) for c in edits), "E_FILTER_PROTECTED")
        return super()._evaluate(edits, mode)
