"""Read-only restore history. No command execution, selection or approval.
A caller must already have the trusted SHA-256 of the exact original bytes.
"""
import restore_columns as columns
from restore_columns import check, parse, encode, digest, prior
from restore_selection import RestoreSelection

RULE = (columns.RULE+" 영수증3. 공통표는 전체표에서 재생. 계획=[선택,판본], "
        "키·표결과로 표준 계획과 지문 재생. 재검사와 수정 결과의 =는 계획과 일치.")
ERRORS = (AttributeError, KeyError, IndexError, TypeError, ValueError, RecursionError, OverflowError)


def _panel(doc):
    first = parse(doc["tools"][0]["result"])
    return RestoreSelection(encode(first["menu"]), first["key"])


def _plan(doc, packing):
    actions = doc["tools"]
    i = 2 if len(actions) > 1 and actions[1]["command"][0] == "run" else 1
    if len(actions) == i:
        return
    act = actions[i]
    check(act["command"] == ["plan-undo", "기준", "선택"])
    if packing:
        plan = parse(act["result"])["plan"]
        ids, revision = plan["selected"], plan["revision"]
    else:
        pair = act["result"]
        check(type(pair) is list and len(pair) == 2)
        ids, revision = pair
    check(type(revision) is str and len(revision) == 64 and all(c in "0123456789abcdef" for c in revision))
    check(type(ids) is list and len(ids) > 0 and all(type(n) is int for n in ids))
    plan = dict(format="omnis-argument-undo/1", key=_panel(doc).key, selected=ids, revision=revision)
    ticket = digest(encode(plan).encode())

    def swap(entry, full, short):
        check(encode(entry["result"]) == encode(full if packing else short))
        entry["result"] = short if packing else full
    swap(act, encode(dict(ticket=ticket, plan=plan)), [ids, revision])
    if len(actions) > i+1:
        check(len(actions) == i+4)
        swap(actions[i+1], revision, "=")
        swap(actions[i+2], encode(dict(verified=True, count=len(ids), revision=revision)), "=")


def _pack(raw, pin):
    doc = parse(raw)
    msg = doc["request"]["messages"][1]
    task = parse(msg["content"])
    shared = "모든행" in task["menu"]
    if shared:
        v = _panel(doc)
        task["menu"] = columns.reopen_panel(v, encode(task["menu"]))
        msg["content"] = encode(task)
    prior.project(doc, True)
    if shared:
        check(msg["content"][0] == "전체표")
        msg["content"][0] = "공통표"
    _plan(doc, True)
    columns._project(doc)
    return encode(dict(sha256=pin, data=dict(rule=RULE, record=doc)))


def receive(wire, pin):
    """Decode only after binding to an independently supplied local fingerprint."""
    try:
        columns._length(wire)
        envelope = parse(wire)
        check(type(pin) is str and len(pin) == 64 and envelope["sha256"] == pin)
        check(encode(envelope) == wire)
        data = envelope["data"]
        if data.get("rule") != RULE:
            return columns.receive(wire, pin)
        doc = data["record"]
        columns._restore(doc)
        columns._length(encode(doc))
        _plan(doc, False)
        msg = doc["request"]["messages"][1]
        shared = msg["content"][0] == "공통표"
        if shared:
            msg["content"][0] = "전체표"
        prior.project(doc, False)
        if shared:
            task = parse(msg["content"])
            task["menu"] = columns.common_panel(_panel(doc))
            msg["content"] = encode(task)
        original = encode(doc)
        columns._length(original)
        check(digest(original.encode()) == pin and _pack(original, pin) == wire)
        return original
    except ERRORS as exc:
        raise ValueError("E_RESTORE_RECEIPT") from exc


def choose(raw, pin, count):
    """Return (wire, previous counts, selected counts, changed).
    Keep the old representation on a tie or disagreement between tokenizers.
    """
    columns._length(raw)
    check(type(pin) is str and digest(raw.encode()) == pin)
    doc = parse(raw)
    check(type(doc) is dict and encode(doc) == raw and "rule" not in doc)
    # The previous encoder only handles full and input panels. Its reader
    # also accepts the original envelope, used as baseline for shared panels.
    try:
        menu = parse(doc["request"]["messages"][1]["content"])["menu"]
        shared = type(menu) is dict and "모든행" in menu
        if shared:
            columns.reopen_panel(_panel(doc), encode(menu))
    except ERRORS as exc:
        raise ValueError("E_RESTORE_PANEL") from exc
    if shared:
        old = encode(dict(sha256=pin, data=doc))
        before = count(old)
    else:
        old, base, candidate, used = columns.choose(raw, pin, count)
        before = candidate if used else base
    check(columns.receive(old, pin) == raw)
    check(bool(before) and all(type(n) is int and n >= 0 for n in before.values()))
    try:
        trial = _pack(raw, pin)
        check(receive(trial, pin) == raw)
    except ERRORS:
        return old, before, before, False
    after = count(trial)
    check(before.keys() == after.keys() and all(type(n) is int and n >= 0 for n in after.values()))
    if all(after[k] < n for k,n in before.items()):
        return trial, before, after, True
    return old, before, before, False
