"""One read-only retry. The model must identify the actual words and their relation."""
from hashlib import sha256
import json
from pathlib import Path

import omnis_reconsider as base

core, need = base.core, base.need
NOTICE = base.NOTICE
INSTRUCTION = """사용처 확인 완료. 아래 문장을 다시 읽고 단가의 적용 단위를 원문 그대로 골라 주세요.
'당' 또는 '마다'로 끝나는 구절을 빠짐없이 등장 순서대로 골라요. 명사와 단위는 붙여서 한 구절입니다. '할 때마다'도 별도 수량입니다. '한 개당'은 수량에 비례합니다. 사용처와 가격은 빼세요.
'컵 한 개당 하루마다' → 첫째 '컵 한 개당', 둘째 '하루마다', 관계 '두 수량의 곱'
'마을당' → 첫째 '마을당', 둘째 '없음', 관계 '한 수량당'
'처음 한 번만' → 첫째 '처음 한 번만', 둘째 '없음', 관계 '처음 한 번만'
불분명한 항목은 모름입니다.
"""


def spans(request):
    # Only surface forms from the request. No project, parser, or reference answer.
    words = request.split()
    return list(dict.fromkeys(" ".join(words[start:i+1])
        for i, end in enumerate(words) if end.endswith(("당", "마다", "만", "번에", "씩"))
        for start in range(max(1, i-3), i+1)
        if not words[start].endswith(("은", "는", "에서")) and
        not any(w.endswith(("당", "마다", "만")) for w in words[start:i])))


def schema(request):
    choices = spans(request)
    return base.reader.schema(첫째=choices+["모름"], 둘째=choices+["없음","모름"], 관계=["한 수량당","두 수량의 곱","처음 한 번만","모름"])


def prompt(request):
    return INSTRUCTION + request

IMAGE = Path(__file__).resolve().parents[3] / "build/quote/인용검사.obc"
EXPECTED = "9c06a9f55264554270394832af239f8f1150ea3797ac901333aa809d4184b77e"
RELATIONS = {"한 수량당": "하나", "두 수량의 곱": "곱", "처음 한 번만": "고정"}


def decode(raw, fields):
    if type(raw) != str or len(raw) > 4096:
        return None
    try:
        obj = json.loads(raw, object_pairs_hook=core.unique)
    except (TypeError, ValueError, RecursionError):
        return None
    if type(obj) != dict or set(obj) != set(fields) or any(
            type(obj[k]) != str or obj[k] not in spec["enum"] for k, spec in fields.items()):
        return None
    return obj


def verify(request, proposal, raw, invoke):
    """No access to the preview's answer or to an expected edit while decoding the evidence."""
    answer = decode(raw, schema(request)["properties"])
    if not answer or "모름" in answer.values():
        return dict(status="shape" if not answer else "unknown", rule=0)
    proof = proposal["evidence"]["request"]
    part = proof["results"][1]
    start, stop = part["byteRange"]
    full = part["text"]
    text = request.encode()
    need(proposal["request"] == request and proof["coordinates"] == "text" and
         sha256(text).hexdigest() == proof["fileSha256"] and 0 <= start < stop <= len(text)
         and text[start:stop] == full.encode(), "E_REQUEST")
    detail = base.reader.editor.DETAIL.fullmatch(full)
    if not detail or not full.startswith(detail["phrase"]) or "매번" in full:
        return dict(status="scope", rule=0)
    phrase = detail["phrase"]
    if len(phrase) > 128 or "  " in phrase or phrase != phrase.strip():
        return dict(status="scope", rule=0)
    x, y = [a["words"] for a in proposal["intent"]["dimensions"]["axes"]]
    left = answer["첫째"]
    right = "" if answer["둘째"] == "없음" else answer["둘째"]
    relation = RELATIONS[answer["관계"]]
    args = (phrase, x, y, left, right, relation)
    need(sha256(IMAGE.read_bytes()).hexdigest() == EXPECTED, "E_QUOTE_IMAGE")
    value = invoke("run", IMAGE, "표현::인용", *[a for v in args for a in ("--arg", core.wire(v))])
    need(type(value) is int and value in (-1,1,2,3,4), "E_QUOTE_VALUE")
    record = dict(status="verified" if value > 0 else "mismatch", rule=max(0,value),
                  phrase=phrase, answer=answer, sha256=proof["fileSha256"])
    if value > 0:
        end = start + len(left.encode())
        ranges = [[start,end]]
        if right:
            ranges.append([end+1,end+1+len(right.encode())])
        need(ranges[-1][1] == start+len(phrase.encode()) <= stop and
             [text[a:b].decode() for a,b in ranges] == ([left,right] if right else [left]), "E_RANGE")
        record.update(byteRanges=ranges)
    return record


def resolve(request, project, invoke, turn, preview, *, example, trace):
    """Keep the common conflict trigger. Only replace the retry and retain its actual response."""
    need(not example, "E_OPTIONS")
    proposals = []

    def inspect():
        result = preview()
        proposals.append(result)
        return result

    def exchange(messages, spec):
        if trace.get("retry") is None:
            return turn(messages, spec)
        proposal, = proposals
        first = trace["first"]
        need(len(messages) == 6 and first["role"] == proposal["intent"]["role"]
             and first["rule"] != proposal["intent"]["rule"] and "quotes" not in trace, "E_TRIGGER")
        retry = [*messages[:-1], dict(role="user", content=prompt(request))]
        raw = turn(retry, schema(request))
        decision = verify(request, proposal, raw, invoke)
        trace["quotes"] = decision
        # Internal transport to the existing reader. This is not another model response.
        rule = decision["rule"]
        if not rule and decision["status"] != "unknown":
            return "{}"
        name = trace["catalog"]["기준"][rule-1] if rule else "모름"
        return core.wire(dict(사용처=first["role"], 기준=name))

    return base.resolve(request, project, invoke, exchange, inspect, example=False, trace=trace)
