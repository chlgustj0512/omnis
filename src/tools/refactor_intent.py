"""Resolve a conservative subset of extraction requests against checked declarations.

The compiler supplies identities, parentage and assignment targets. Explicit
source numbers are checked only with a named function and never used as IDs.
"""
from copy import deepcopy
import json
import re
from unicodedata import normalize

from refactor_ops import Refusal, children, descend, expressions, require
from refactor_block import HEADS, interval


def mentions(text, names):
    """Exact case, NFC, optional internal spacing, Korean particles. Prefer longest overlap."""
    hits = []
    for name in set(names):
        if len(name) < 2 and not re.search(r"[‘“「\x22\x27`]" + re.escape(name) + r"[’”」\x22\x27`]", text):
            continue
        pattern = r"(?<!\w)" + r"\s*".join(map(re.escape, name))
        pattern += r"(?=(?:(?:이랑|에서|까지|만을|만|과|와|은|는|이|가|을|를|의|도|에|로|하고))?(?!\w))"
        for match in re.finditer(pattern, text):
            hits.append((match.start(), -match.end(), name))
    end = 0
    for start, negend, word in sorted(hits):
        if start >= end:
            end = -negend
            yield word


def clauses(text):
    # Separate clauses before classifying the direction of an edit.
    parts = re.split(r"[.!?;\n]+|(?<=두고)|(?<=남기고)|(?<=유지하고)|(?<=옮기고)|(?<=분리하고)|"
                     r"(?:,\s*|\s+and\s+)(?=keep\b|leave\b|preserve\b|move\b|extract\b|do not\b)", text, flags=re.I)
    for clause in parts:
        protected = re.search(r"남겨|남기|유지(?!비)|그대로|두고|건드리지|빼지\s*마|옮기지|분리하지|"
                              r"\b(?:keep|leave|preserve|unchanged|do not|don't)\b", clause, re.I)
        yield clause, bool(protected)


def directives(text, helper, catalog):
    """Keep inferred constraints visible. Unmatched prose is never claimed to be verified."""
    text = normalize("NFC", text)
    text = re.sub(r"(?<!\w)" + re.escape(helper) + r"(?!\w)", " ", text)
    names = {s for f in catalog for s in f["bindings"]} - {helper}
    targets = {f["target"] for f in catalog}
    take, keep, owners, excluded = set(), set(), set(), set()
    optional = False
    for clause, protected in clauses(text):
        # Compound identifiers such as 반환금액 are not control keywords.
        def keyword(ko, en):
            return re.search(r"(?<!\w)(?:(?:" + ko + r")(?:(?:은|는|이|가|을|를|만|과|와|도|까지|까지는|까지도))?"
                             r"(?!\w)|(?:" + en + r")\b)", clause, re.I)
        refs = set(mentions(clause, names))
        if keyword("반복(?:문)?", "loop|iteration"):
            refs.add("@loop")
        if keyword("조건(?:문)?|분기", r"condition|if\s+(?:statement|block)"):
            refs.add("@if")
        if keyword("반환(?:문|식)?", "return"):
            if re.search(r"선택|도\s*(?:돼|됨|괜찮)|\b(?:may|optional|optionally)\b", clause, re.I):
                optional = True
            else:
                refs.add("@return")
        if keyword("전파(?:하고|해서|하는)?", "propagate"):
            refs.add("@propagate")
        (keep if protected else take).update(refs)
        (excluded if protected else owners).update(mentions(clause, targets))
    return dict(take=sorted(take), keep=sorted(keep), owners=sorted(owners),
                excluded=sorted(excluded), optionalReturn=optional and "@return" not in keep | take)


def ranges(nodes, fn, rule):
    """Return exact adjacent siblings. Do not lift nested computations across a branch."""
    take, keep = set(rule["take"]), set(rule["keep"])
    def facts(node):
        keys = set()
        kind = node["kind"]
        if kind in ("const", "var"):
            keys.add(node["attributes"]["name"])
        elif kind in ("loop", "if", "return"):
            keys.add("@" + kind)
        elif kind == "set":
            keys.add(nodes[node["attributes"]["target"]]["attributes"]["name"])
        if "@propagate" in take | keep:
            def inspect(e):
                if e[0] == "propagate":
                    keys.add("@propagate")
                return e
            expressions(deepcopy(node), inspect)
        return keys

    for parent in descend(nodes, fn):
        if parent["kind"] not in HEADS:
            continue
        rows = children(nodes, parent)
        covers = []
        for row in rows:
            direct = facts(row)
            # Only select a whole control statement if the request mentions
            # that block. Within it, an update counts against the binding
            # it writes, not against a same-named initializer elsewhere.
            if row["kind"] in ("loop", "if", "return") and "@" + row["kind"] not in take:
                covers.append(set())
                continue
            covered = direct.copy()
            for inner in descend(nodes, row):
                if inner is not row:
                    covered.update(facts(inner) - {"@return"})
            if covered & keep or row["kind"] == "set":
                covers.append(set())
            else:
                covers.append(covered & take)
        for start, first in enumerate(covers):
            if not first:
                continue
            found = set()
            for end in range(start, len(rows)):
                if not covers[end] or found & covers[end]:
                    break
                found.update(covers[end])
                if found == take:
                    chosen = [n["id"] for n in rows[start:end+1]]
                    yield chosen
                    if (rule["optionalReturn"] and end+2 == len(rows) and rows[-1]["kind"] == "return"
                            and not facts(rows[-1]) & keep):
                        yield chosen + [rows[-1]["id"]]
                    break


def source_root(project, file, fn, path):
    from refactor_explore import function_root
    rows = []
    if file.endswith(".ons"):
        rows = json.loads(project.run("locate", path, "--type"))["statements"]
    return function_root(project, file, fn, rows)


def resolve(project, catalog, sources, helper, *, offer=None):
    rule = directives(project.a.request, helper, catalog)
    take, keep = set(rule["take"]), set(rule["keep"])
    plan = dict(**rule, name=helper)
    def ask(text):
        return dict(plan, question=text)

    quoted = set(re.findall(r"[‘“「\x22\x27`](\w+)[’”」\x22\x27`]", project.a.request))
    unknown = quoted - {helper} - take - keep - set(rule["owners"]) - set(rule["excluded"])
    if unknown:
        return ask("따옴표로 지정한 이름을 구별하지 못했습니다. " + ", ".join(sorted(unknown)))
    if re.search(r"(?<!\w)(?:아닌|말고|제외|except|instead|not)(?!\w)", project.a.request, re.I):
        return ask("제외할 범위를 구별하기 어렵습니다. 옮길 것과 남길 것을 따로 적어 주세요.")
    from refactor_sources import relation, resolve_sources
    query = relation(project.a.request, helper, catalog)
    if query:
        if set(rule["owners"]) & set(rule["excluded"]) or re.search(
                r"\d+-\d+|표시한|선택한|\b(?:highlighted|selected)\b", project.a.request, re.I):
            return ask("값의 출처 요청과 별도 위치 지정을 함께 사용할 수 없습니다.")
        return resolve_sources(project, catalog, sources, plan, query, ask, offer=offer)
    if take & keep or set(rule["owners"]) & set(rule["excluded"]):
        return ask("옮길 계산과 남길 계산이 겹칩니다. 각각 무엇인가요?")
    address = r"[1-9]\d*(?:-[1-9]\d*)+"
    numbers = re.findall(address, project.a.request)
    if numbers:
        prefix = r"(?:의|문장|lines?)" if offer is None else r"(?:의|문장|lines?|함수에서|에서)"
        match = re.search(prefix + r"\s+(" + address + r")"
                          r"(?:(?:부터\s*|\s*\.\.\s*|\s+to\s+)(" + address + r"))?"
                          r"(?=까지|\s|$|[.!,])", project.a.request, re.I)
        if not match or len(rule["owners"]) != 1 or [x for x in match.groups() if x] != numbers:
            return ask("번호와 소속을 함께 확인할 수 없습니다. 어느 함수의 어느 문장인가요?")
        plan["position"] = "..".join(numbers)
    if not numbers and (not take or take == {"@return"}):
        if offer and not take and not re.search(
                r"표시한|선택한|위에서\s*말한|(?:분리|옮기|바꾸|빼)지|\b(?:highlighted|selected|don't|never)\b",
                project.a.request, re.I):
            for row, (_, nodes, fn, path) in zip(catalog, sources, strict=True):
                target = row["target"]
                if (not rule["owners"] or target in rule["owners"]) and target not in rule["excluded"]:
                    offer(target, row["file"], nodes, fn, path, None, plan)
        return ask("옮길 값 이름이나 조건문·반복문을 알려 주세요.")
    if re.search(r"표시한|선택한|위에서\s*말한|\b(?:highlighted|selected)\b", project.a.request, re.I):
        return ask("앞서 고른 영역을 볼 수 없습니다. 분리할 계산을 알려 주세요.")

    variants = [rule]
    if offer and not numbers and len(take) > 1:
        # Only a separate, explicitly optional clause can make a named
        # calculation optional. Never drop a name required in another clause.
        optional, required = set(), set()
        for clause, protected in clauses(project.a.request):
            if not protected:
                bucket = optional if re.search(r"(?:옮겨|넣어|포함해)도\s*(?:돼|됨|괜찮)|\boptionally\b", clause, re.I) else required
                bucket.update(mentions(clause, take))
        loose = optional - required
        if loose and take - loose:
            variants.append(dict(rule, take=sorted(take - loose), keep=sorted(keep | loose)))
    choices = []
    for row, (_, nodes, fn, path) in zip(catalog, sources, strict=True):
        owner = row["target"]
        if (rule["owners"] and owner not in rule["owners"]) or owner in rule["excluded"]:
            continue
        if numbers:
            root = source_root(project, row["file"], fn, path)
            if not root:
                continue
            try:
                _, _, selected, _ = interval(nodes, fn, plan["position"], root)
            except Refusal:
                continue
            if not take and not keep:
                choices.append((owner, row["file"], nodes, fn, path, selected))
                continue
        for variant in variants:
            for ids in ranges(nodes, fn, variant):
                if not numbers or selected == ids:
                    if offer:
                        offer(owner, row["file"], nodes, fn, path, ids, dict(plan, **variant))
                    else:
                        choices.append((owner, row["file"], nodes, fn, path, ids))
    if offer:
        for candidate in choices:
            offer(*candidate, plan)
        return ask("일치하는 구간을 찾지 못했습니다. 옮길 계산과 남길 계산을 확인하세요.")
    if not choices:
        return ask("요청한 계산을 한 구간으로 찾지 못했습니다. 함께 옮겨도 되는 계산을 알려 주세요.")
    owner, file, nodes, fn, path, ids = choices[0]
    if any(c[0] != owner or c[1] != file or c[3]["id"] != fn["id"] or c[5][:len(ids)] != ids
           for c in choices[1:]):
        targets = sorted({c[0] for c in choices})
        return ask("일치하는 구간이 여러 개입니다. 어느 계산인가요? " + ", ".join(targets))
    root = source_root(project, file, fn, path)
    if not root:
        return ask("동명 함수를 구별할 수 없습니다. 소속을 확인해 주세요.")
    from refactor_sources import addresses
    paths = addresses(nodes, fn, root)
    spans = {}
    for *_, chosen in choices:
        span = paths[chosen[0]]
        if len(chosen) > 1:
            span += ".." + paths[chosen[-1]]
        spans[span] = chosen
    return dict(plan, target=owner, spans=spans)


def check(plan, target, chosen):
    require("question" not in plan, "E_INTENT " + plan.get("question", ""))
    require(plan["target"] == target, "E_INTENT 요청에서 찾은 함수와 선택한 함수가 다릅니다.")
    require(chosen in plan["spans"].values(), "E_INTENT 옮길 계산이나 남길 계산이 요청과 다릅니다.")
    return {k: v for k, v in plan.items() if k != "spans"}
