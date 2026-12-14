"""Review a single assignment identified by its preceding direct write.
The host supplies an explicit name or declaration ID, not free-form text.
This helper can only read. WriteReview still requires independent approval."""
from hashlib import sha256
import json
from unicodedata import normalize
from member_selection import query_members
from write_selection import _rows, WriteReview


def predecessors(report, revision, into):
    """A conservative shortcut for one binding with peer statements.
    Do not narrow an uncertain set by removing hard-to-describe candidates."""
    entries = _rows(report, revision, into)
    if report.get("analysis") != "possible":
        raise ValueError("앞선 대입을 확인할 수 없습니다.")
    origins = report["origins"]
    candidates = {}
    binding = report["matches"][0].get("binding")
    for item, row in zip(entries, report["matches"], strict=True):
        refs = row.get("previous")
        if (not binding or row.get("binding") != binding or item.role != "set"
                or row.get("onPath") is not True or item.in_loop
                or not isinstance(refs, list) or len(refs) != 1
                or type(refs[0]) is not int or not 0 <= refs[0] < len(origins)):
            raise ValueError("반복 또는 여러 실행 경로의 대입을 하나로 좁힐 수 없습니다.")
        origin = origins[refs[0]]
        expr = origin.get("expression")
        if (not origin.get("statement") or not isinstance(expr, list) or len(expr) != 2
                or expr[0] != "ref" or not isinstance(expr[1], str) or not expr[1]):
            raise ValueError("앞선 대입이 선언 하나를 직접 읽어야 합니다.")
        name = report["names"].get(expr[1])
        if not name:
            raise ValueError("앞선 값의 이름이 없습니다.")
        candidates.setdefault(name, []).append((expr[1], item))
    return candidates


def select_previous(report, revision, into, *, after=None, after_id=None):
    if (after is None) == (after_id is None):
        raise ValueError("앞선 값 이름 또는 그 선언의 고정 번호 하나를 지정하세요.")
    options = predecessors(report, revision, into)
    if after_id is not None:
        hits = [item for group in options.values() for key, item in group if key == after_id]
    else:
        hits = [item for key, item in options.get(normalize("NFC", after), [])]
    if len(hits) != 1:
        raise ValueError("앞선 값을 지정해도 대입 문장 한 곳이 정해지지 않습니다.")
    return hits[0]


def snapshot_maps(snapshot, revision):
    """Use only the exact canonical bytes for a natively checked revision."""
    if type(snapshot) is not bytes:
        raise ValueError("열린 정규 문서의 원본 바이트가 필요합니다.")
    def canonical(doc):
        return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    doc = json.loads(snapshot)
    if (not isinstance(doc, dict) or doc.get("revision") != revision
            or canonical(doc) != snapshot
            or sha256(canonical({k:v for k,v in doc.items() if k != "revision"})).hexdigest() != revision):
        raise ValueError("열린 문서와 조회 판본이 다릅니다.")
    nodes = {r["id"]:r for r in doc["nodes"]}
    parents = {child["id"]:n for n in doc["nodes"] for child in n["children"]}
    return nodes, parents


def loaded_view(snapshot, report, revision, into):
    """This projection intentionally accepts a smaller set than --history.
    Never jump over a branch, loop or return."""
    nodes, parents = snapshot_maps(snapshot, revision)
    options = _rows(report, revision, into)
    ids = {item.identity for item in options}
    if not ids <= parents.keys() or len({parents[i]["id"] for i in ids}) != 1:
        raise ValueError("같은 묶음의 대입만 열린 문서에서 찾습니다.")
    block = parents[options[0].identity]
    if block["kind"] == "case":
        match = parents[block["id"]]
        fn = parents[match["id"]]
        if match["kind"] != "match" or fn["kind"] != "function":
            raise ValueError("여러 갈래가 겹쳐 있습니다.")
        for child in fn["children"]:
            if child["id"] == match["id"]:
                break
            if nodes[child["id"]]["kind"] not in ("input","output","var","const","set"):
                raise ValueError("대조에 앞서 실행 경로가 나뉩니다.")
    elif block["kind"] != "function":
        raise ValueError("직선으로 이어지는 대입만 지원합니다.")
    latest = {}
    evidence = {}
    origins = []
    names = {}
    for child in block["children"]:
        item = nodes[child["id"]]
        kind = item["kind"]
        if kind not in ("input","output","var","const","set"):
            break
        if kind not in ("var","set"):
            continue
        binding = item["id"] if kind == "var" else item["attributes"]["target"]
        if item["id"] in ids:
            if binding not in latest:
                raise ValueError("같은 묶음 안에서 앞선 대입을 찾지 못했습니다.")
            prior = latest[binding]
            expr = prior["attributes"]["value"]
            if expr[0] != "ref":
                raise ValueError("앞선 값이 직접 읽기가 아닙니다.")
            names[expr[1]] = nodes[expr[1]]["attributes"]["name"]
            evidence[item["id"]] = dict(binding=binding, previous=[len(origins)], onPath=True)
            origins.append(dict(statement=prior["id"],expression=expr))
        latest[binding] = item
    if set(evidence) != ids:
        raise ValueError("중간에 실행 경로가 나뉩니다. 전체 경로를 조회하세요.")
    return {**report, "analysis":"possible", "origins":origins, "names":names,
            "matches":[{**r, **evidence[r["statement"]]} for r in report["matches"]]}


def review_after(tool, package, revision, caller, kind, owner, member, *,
                 into, value, scope=None, after=None, after_id=None,
                 module=None, owner_module=None, form=None, snapshot=None):
    if scope != "statement" or (after is None and after_id is None):
        return None
    if type(value) is not int or not into:
        raise ValueError("정수와 값을 받는 이름이 필요합니다.")
    into = normalize("NFC", into)
    query = (caller, kind, owner, member)
    package, filters, data = query_members(tool, package, revision, query, module, owner_module,
                                           form, "--into", into, "--write", "set",
                                           "--writes" if snapshot is not None else "--history")
    if snapshot is not None:
        data = loaded_view(snapshot, data, revision, into)
    item = select_previous(data, revision, into, after=after, after_id=after_id)
    return WriteReview(package, revision, query, filters, into, item, value)
