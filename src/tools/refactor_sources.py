"""Select the calculations feeding a checked statement. Keep the consumer in place."""
from copy import deepcopy
from functools import partial
import json
import re

from refactor_block import interval
from refactor_ops import children, descend, expressions, index, require, Refusal

ISSUES = {
    "empty": "같은 본문에서 값을 준비하는 문장이 없습니다.",
    "gap": "필요한 계산 사이에 다른 문장이 있습니다. 그 문장도 옮길지 확인하세요.",
    "conditional": "조건이나 반복 안에서 값이 바뀝니다. 분리할 범위를 확인하세요.",
}


def reads(statement):
    result = set()
    def visit(expr):
        if expr[0] == "ref":
            result.add(expr[1])
        return expr
    expressions(deepcopy(statement), visit)
    return result


def expected(nodes, parent, sink, chain):
    """Independent forward check. Bind each use to the most recent definition
    at that point. Join control-dependent writes as unknown until overwritten."""
    latest, edges, uncertain, order = {}, {}, set(), []
    for row in children(nodes, parent):
        uid = row["id"]
        if uid == sink or row["kind"] in ("const", "var", "set"):
            edges[uid] = {latest[k] for k in reads(row) if k in latest}
        if uid == sink:
            break
        order.append(uid)
        if row["kind"] in ("const", "var"):
            latest[uid] = uid
        elif row["kind"] == "set":
            latest[row["attributes"]["target"]] = uid
        elif row["children"]:
            for inner in descend(nodes, row):
                if inner["kind"] == "set":
                    uncertain.add(inner["id"])
                    latest[inner["attributes"]["target"]] = inner["id"]
    else:
        raise Refusal("E_SCOPE 대상을 같은 본문에서 찾지 못했습니다.")
    chosen, todo = set(), list(edges[sink])
    while todo:
        uid = todo.pop()
        if uid in uncertain:
            return "conditional", []
        if uid not in chosen:
            chosen.add(uid)
            if chain:
                todo.extend(edges[uid])
    if not chosen:
        return "empty", []
    positions = [i for i, uid in enumerate(order) if uid in chosen]
    if len(positions) != positions[-1] - positions[0] + 1:
        return "gap", []
    return "ready", [order[i] for i in positions]


def addresses(nodes, fn, root):
    paths = {}
    if root:
        paths[fn["id"]] = root
        for n in descend(nodes, fn):
            for edge in n["children"]:
                paths[edge["id"]] = paths[n["id"]] + "-" + edge["positionKey"]
    return paths


def origins(project, path, doc, nodes, fn, sink, mode, root):
    """Check native evidence before offering a candidate or accepting a save."""
    parent, _, selected, _ = interval(nodes, fn, sink, root)
    require(len(selected) == 1, "E_RANGE 값을 사용하는 문장 하나를 선택하세요.")
    uid = selected[0]
    try:
        result = json.loads(project.run("value-flow", path, "--producers", uid,
                                        "--expect-revision", doc["revision"]))
    except Refusal as exc:
        if "E_ARGUMENT" in str(exc):
            raise Refusal("E_VERSION 값의 출처를 지원하는 build-sources 실행기가 필요합니다.") from None
        raise
    require(result["format"] == "omnis-producers/1" and result["revision"] == doc["revision"]
            and result["packageId"] == doc["packageId"] and result["sink"]["id"] == uid,
            "E_STALE 다른 판본이나 다른 문장의 값 흐름입니다.")
    status, ids = expected(nodes, parent, uid, mode == "chain")
    actual = result[mode]
    require(actual["status"] == status and [x["id"] for x in actual["statements"]] == ids,
            "E_SCOPE 계산 출처와 참조 관계를 대조하지 못했습니다.")

    # Show paths from the source, never numbers reassigned by package sorting.
    paths = addresses(nodes, fn, root)
    info = dict(mode=mode, sink=paths.get(uid, uid), status=status)
    if status in ("conditional", "gap"):
        barrier = actual["barrier"]["id"]
        require(barrier in {n["id"] for n in descend(nodes, parent)}, "E_SCOPE 확인할 수 없는 문장입니다.")
        info["barrier"] = paths.get(barrier, barrier)
    return ids, info


def issue(info):
    where = "  " + info["barrier"] if "barrier" in info else ""
    return ISSUES[info["status"]] + where


def selector(project, path, doc, fn, item, root):
    key, _, sink = item.partition(":")
    require(sink and ".." not in sink, "E_RANGE @direct:값 또는 @chain:값 형식으로 지정하세요.")
    ids, info = origins(project, path, doc, index(doc), fn, sink, key[1:], root)
    if not ids:
        raise Refusal("E_FEED " + issue(info))
    return ids, info


# Optional natural-language route. Never treat a request for a producer as
# permission to move the named consumer. No implicit choice of depth.
KO = re.compile(r"에\s*(?:(바로|직접)\s*)?(?:들어가는|필요한|쓰이는|사용되는)\s*"
                r"(?:(모든|전체)\s*)?계산(?:들)?\s*(전체|전부)?")
EN = re.compile(r"\b(direct inputs to|direct calculations feeding|all calculations feeding|"
                r"calculations feeding|inputs to)\s+", re.I)


def relation(request, helper, catalog):
    """A role cue is a selector only if it identifies one existing consumer."""
    text = re.sub(r"(?<!\w)" + re.escape(helper) + r"(?!\w)", " ", request)
    ko, en = list(KO.finditer(text)), list(EN.finditer(text))
    if not ko and not en:
        if re.search(r"(?:들어가는|쓰이는|필요한|만들기\s*위한)\s*(?:중간\s*)?(?:값|식|계산)|"
                     r"\b(?:inputs? of|feeding into|calculations? for)\b", text, re.I):
            return "", ""
        return None
    from refactor_intent import clauses
    if any(protected and (KO.search(c) or EN.search(c)) for c, protected in clauses(text)):
        return "", ""
    if len(ko) + len(en) != 1:
        return "", ""
    if ko:
        match = ko[0]
        direct, chain = bool(match[1]), bool(match[2] or match[3])
        prefix = text[:match.start()].rstrip()
        def matches(s):
            return re.search(r"(?<!\w)" + s + r"(?:\s*계산)?$", prefix)
        final = matches(r"(?:마지막|최종)\s*반환(?:값|문|식)?")
    else:
        match = en[0]
        direct, chain = match[1].lower().startswith("direct"), match[1].lower().startswith("all")
        suffix = text[match.end():].lstrip()
        def matches(s):
            return re.match(s + r"(?!\w)", suffix)
        final = matches(r"(?:the\s+)?final\s+return")
    mode = "direct" if direct and not chain else "chain" if chain and not direct else ""
    def unique_role(sink, pattern):
        # The cue names the reader once. A second unprotected mention could
        # ask us to move that reader as well, which this operation never does.
        token = r"(?<!\w)" + pattern + r"(?=(?:이랑|에서|까지|만을|만|과|와|은|는|이|가|을|를|의|도|에|로|하고)?(?!\w))"
        count = sum(len(re.findall(token, part)) for part, protected in clauses(text) if not protected)
        return (mode, sink) if count == 1 else ("", "")

    if final:
        return unique_role("@return", r"(?:반환(?:값|문|식)?|(?i:return))")
    names = {v for row in catalog for v in row["bindings"] if v != helper}
    found = {name for name in names if matches(r"[‘“「\x22\x27]?" + r"\s*".join(map(re.escape, name))
                                               + r"[’”」\x22\x27]?")}
    if len(found) != 1:
        return "", ""
    sink = found.pop()
    return unique_role(sink, r"\s*".join(map(re.escape, sink)))


def resolve_sources(project, catalog, sources, plan, query, ask, *, offer=None):
    mode, sink = query
    if not mode or not sink:
        return ask("어느 값에 바로 들어가는 계산인가요? 앞 단계까지 포함하면 ‘필요한 계산 전체’라고 적어 주세요.")
    matches = []
    for row, (doc, nodes, fn, path) in zip(catalog, sources, strict=True):
        owner = row["target"]
        if (plan["owners"] and owner not in plan["owners"]) or owner in plan["excluded"]:
            continue
        if sink == "@return":
            body = children(nodes, fn)
            targets = body[-1:] if body and body[-1]["kind"] == "return" else []
        else:
            targets = [n for n in descend(nodes, fn) if n["kind"] in ("const", "var")
                       and n["attributes"]["name"] == sink]
        matches.extend((row, doc, nodes, fn, path, n["id"]) for n in targets)
    if offer and matches:
        # An origin lookup launches the native checker. Defer it until the
        # matching consumer is on the visible page. Never display unverified IDs.
        for match in matches:
            row, _, nodes, fn, path, _ = match
            lookup = partial(source_plan, project, match, dict(plan), mode, sink, ask)
            offer(row["target"], row["file"], nodes, fn, path, lookup, plan)
        return ask("어느 곳에 쓰이는 계산을 분리할까요?")
    if len(matches) != 1:
        names = ", ".join(sorted({m[0]["target"] for m in matches}))
        return ask("계산이 들어가는 곳을 하나로 확인할 수 없습니다. 함수 이름을 지정해 주세요. " + names)
    return source_plan(project, matches[0], plan, mode, sink, ask)


def source_plan(project, match, plan, mode, sink, ask, *, root=None):
    from refactor_intent import source_root
    row, doc, nodes, fn, path, uid = match
    if root is None:
        root = source_root(project, row["file"], fn, path)
    if not root:
        return ask("원본의 문장 번호를 확인할 수 없습니다. 소속을 지정해 주세요.")
    ids, info = origins(project, path, doc, nodes, fn, uid, mode, root)
    plan["feeding"] = info
    if not ids:
        return ask(issue(info))

    # Store a contract for computations, not for every reference to them.
    changed = set()
    for key in ids:
        n = nodes[key]
        binding = nodes[n["attributes"]["target"]] if n["kind"] == "set" else n
        changed.add(binding["attributes"]["name"])
        def note_propagation(expr):
            if expr[0] == "propagate":
                changed.add("@propagate")
            return expr
        expressions(deepcopy(n), note_propagation)
    if (set(plan["take"]) - {sink}) - changed or set(plan["keep"]) & changed:
        return ask("값의 출처가 함께 옮기거나 남기라고 한 계산과 다릅니다. 범위를 확인해 주세요.")
    plan["keep"] = sorted(set(plan["keep"]) | {sink})
    plan["take"] = sorted(changed)
    # Produce the same user-facing addresses as a direct block request.
    positions = addresses(nodes, fn, root)
    span = positions[ids[0]]
    if len(ids) > 1:
        span += ".." + positions[ids[-1]]
    return dict(plan, target=row["target"], spans={span: ids})
