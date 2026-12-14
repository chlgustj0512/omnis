"""Read-only clarification for a conflict between two independently derived rules."""
import json

import omnis_examples as reader

core, need = reader.core, reader.need
NOTICE = "두 계산 기준의 해석이 달라 저장하지 않았습니다. 처음 요청을 다시 읽고 사용처와 기준을 한 번만 다시 선택하세요. 확실하지 않으면 모름을 고르세요."


def difference(project, invoke, rules, pair):
    details, report = reader.describe(project, invoke, core.read(project / "goals.json"), rules)
    need(details is not None, "E_UNRESOLVED")
    for row in details["단가를 1 올릴 때 기준별 증가량"]:
        increases = {rule: row["증가량"][rule] for rule in pair}
        if len(set(increases.values())) == 2:
            return {"수량": row["수량"], "단가를 1 올릴 때 증가량": increases}, report
    need(False, "E_UNRESOLVED")


def resolve(request, project, invoke, turn, preview, *, example, trace):
    """No hidden labels or write capability. Authorization stays with the caller."""
    dialog = []

    def exchange(messages, schema):
        answer = turn(messages, schema)
        dialog[:] = [*messages, dict(role="assistant", content=answer)]
        return answer

    selected = reader.choose(request, project, invoke, exchange, False, trace)
    trace.update(first=selected, retry=None)
    if selected["status"] != "chosen":
        return selected
    proposal = preview()
    if proposal["status"] != "review":
        return selected
    intent = proposal["intent"]
    if selected["role"] != intent["role"] or selected["rule"] == intent["rule"]:
        return selected

    rules = trace["catalog"]["기준"]
    indices = sorted([selected["rule"], intent["rule"]])
    need(len(set(rules)) == 4 and 1 <= indices[0] < indices[1] <= 4, "E_RULES")
    pair = [rules[i - 1] for i in indices]
    notice = {"다르게 해석한 기준": pair}
    if example:
        notice["계산 예시"], trace["evidence"] = difference(project, invoke, rules, pair)
    trace["retry"] = notice
    dialog.append(dict(role="user", content=NOTICE + "\n" + core.wire(notice)))
    schema = reader.schema(사용처=trace["roles"] + ["모름"], 기준=rules + ["모름"])
    raw = turn(dialog, schema)
    try:
        answer = json.loads(raw, object_pairs_hook=core.unique)
    except (ValueError, TypeError):
        return core.hold("shape")
    fields = schema["properties"]
    if type(answer) != dict or set(answer) != set(fields) or any(
        answer[k] not in spec["enum"] for k, spec in fields.items()
    ):
        return core.hold("shape")
    if answer["사용처"] == "모름":
        return core.ask("ask-target")
    if answer["기준"] == "모름":
        return core.ask("ask-basis")
    return dict(status="chosen", role=answer["사용처"], rule=rules.index(answer["기준"]) + 1)
