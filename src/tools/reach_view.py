"""Optional, read-only caller views for the existing literal reviewer.
Bind to that review's native session. No read from an unpinned source tree.
"""
from collections import defaultdict

PROMPT="""옴니스 프로젝트의 정수 한 곳을 바꿔. 요청이 불명확하면 ask로 보류해. 응답마다 JSON 도구 한 개, 총 4회, edit 최대 2회야.
먼저 list로 현재 값과 사용처, 직접 호출자를 찾아. source로 앱 원문과 더 위의 호출 관계를 확인해. 다른 공개 기능도 쓰는 공통 계산은 그대로 둬.
edit는 조회한 target과 old(현재 정수), new(바꿀 정수), at(values 안의 1부터 세는 순번)을 써. 첫 저장이 최종이야. list, source, ask는 tool만 써."""


class Index:
    def __init__(self, package, flow):
        nodes = {n["id"]: n for n in package["nodes"]}
        if len(nodes) != len(package["nodes"]):
            raise ValueError("E_DUPLICATE")
        self.public, _ = flow.callers(nodes)
        self.parents = defaultdict(set)
        self.names = {}
        self.visible = set()
        for key, node in nodes.items():
            if node["kind"] != "function":
                continue
            attrs = node["attributes"]
            self.names[key] = attrs["module"] + "::" + attrs["name"]
            if attrs["visibility"] == "public":
                self.visible.add(key)
            pending = [node]
            while pending:
                n = pending.pop()
                for child in flow.edges(n["attributes"]):
                    self.parents[child].add(key)
                pending.extend(nodes[c["id"]] for c in n["children"])
        if len(set(self.names.values())) != len(self.names) or not self.parents.keys() <= self.names.keys():
            raise ValueError("E_REFERENCE")

    def label(self, k):
        return self.names[k] + ("(공개)" if k in self.visible else "")

    def layer(self, key, depth):
        seen = {key}
        current = {key}
        for _ in range(depth):
            current = {p for k in current for p in self.parents[k]} - seen
            seen.update(current)
            if not current:
                break
        return sorted(map(self.label, current))

    def direct(self):
        return {self.label(k): self.layer(k, 1) for k in sorted(self.names, key=self.names.get)}


class CallerView:
    """Mixin for omnis_literals.Review. Publication stays in the host."""
    expanded = False
    depth = 1
    inline = True

    def list_rows(self):
        rows = super().list_rows()
        if not isinstance(rows, list):
            return rows
        lock = self.loader(self.inputs[1], self.initial[1])
        packages = {}
        for p, h in zip(self.inputs[2:], self.initial[2:]):
            doc = self.loader(p, h)
            key = doc["packageId"]
            if key in packages:
                raise ValueError("E_DUPLICATE")
            packages[key] = doc["revision"], Index(doc, self.flow)
        self.graphs = {}
        for entry in lock["imports"]:
            revision, graph = packages[entry["packageId"]]
            if revision != entry["revision"] or entry["alias"] in self.graphs:
                raise ValueError("E_SNAPSHOT")
            self.graphs[entry["alias"]] = graph
        for row in rows:
            g, k = self.bound(row["target"])
            row["직접호출자"] = g.layer(k, 1)
        self.depth = 1
        return rows

    def bound(self, target):
        ref = self.refs[target]
        g = self.graphs[ref["alias"]]
        key = ref["functionId"]
        if g.names[key] != ref["module"] + "::" + ref["function"]:
            raise ValueError("E_REFERENCE")
        return g, key

    def accept(self, action, offered):
        result = super().accept(action, offered)
        if isinstance(result, dict) and "program" in result and self.refs:
            result["직접호출표"] = {name: graph.direct() for name, graph in self.graphs.items()}
            if self.expanded:
                self.depth += 1
                layer = {}
                for target in self.refs:
                    graph, k = self.bound(target)
                    layer[target] = dict(호출자=graph.layer(k, self.depth),
                                         공개사용처=sorted(map(graph.label, graph.public[k])))
                result["추가조회"] = dict(단계=self.depth, 대상=layer)
        return result

    def review(self, action):
        if action["target"] in self.refs:
            graph, key = self.bound(action["target"])
            if len(graph.public[key]) != 1:
                return dict(error="여러 공개 기능이 공유하거나 공개 기능과 연결되지 않은 계산")
        return super().review(action)
