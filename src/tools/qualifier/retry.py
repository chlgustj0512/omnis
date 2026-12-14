"""The model supplies both phrases on a disagreement. No candidate rule enters the prompt."""
import re
import quote_reader as shared
import qualifier_reader as guard

base,core,need=shared.base,shared.core,shared.need
INSTRUCTION="""사용처가 일치합니다. 처음 요청에서 단가를 적용할 수량과 계산에 관계없는 수량을 구분해 원문 그대로 고르세요.
'차량 수와 관계없이 출동할 때마다'의 적용은 '출동할 때마다', 무관은 '차량 수와 관계없이'입니다.
'장비 한 대당 사용 일수와 상관없이'의 적용은 '장비 한 대당', 무관은 '사용 일수와 상관없이'입니다.
사용처나 금액은 빼고, 두 구절 중 불확실한 부분은 모름으로 답하세요.
"""


def schema(q):
    words=q.split()
    snippets=list(dict.fromkeys(" ".join(words[a:i+1]) for i,w in enumerate(words)
        if re.search(r"(당|마다|없이|무관하게|번에|씩)$",w)
        for a in range(max(1,i-4),i+1)
        if not any(x.endswith(("당","마다","없이","무관하게","씩")) for x in words[a:i])))
    return base.reader.schema(적용=snippets+["모름"],무관=snippets+["모름"])


def verify(q,proposal,raw):
    obj=shared.decode(raw,schema(q)["properties"])
    if not obj or "모름" in obj.values():
        return dict(status="shape" if not obj else "unknown",rule=0)
    proof=proposal["evidence"]
    condition=proof["condition"]
    packet=proof["request"]
    stamp=shared.sha256(q.encode()).hexdigest()
    need(packet["fileSha256"]==stamp and proposal["request"]==q and
         packet["coordinates"]=="text" and condition["engine"]==guard.EXPECTED,"E_REQUEST")
    parts=[obj["적용"],obj["무관"]]
    if not condition["activeFirst"]:
        parts.reverse()
    spans=condition["byteRanges"]
    start,stop=packet["results"][1]["byteRange"]
    match=(obj["적용"]==condition["active"] and obj["무관"]==condition["ignored"]
           and " ".join(parts)==condition["phrase"] and len(spans)==2 and spans[0][0]==start
           and spans[0][1]+1==spans[1][0] and spans[1][1]<=stop
           and q.encode()[start:spans[1][1]]==" ".join(parts).encode()
           and all(q.encode()[a:b]==p.encode() for (a,b),p in zip(spans,parts,strict=True)))
    if not match:
        return dict(status="mismatch",answer=obj,sha256=stamp,rule=0)
    # Bind the cited applied input to its actual project slot, never copy the proposed rule.
    axes=proposal["intent"]["dimensions"]["axes"]
    active,=[i for i,a in enumerate(axes,2) if a["id"]==condition["inputId"]]
    need(axes[3-active]["id"]==condition["excludedId"],"E_AXIS")
    return dict(status="verified",answer=obj,sha256=stamp,rule=active,phrase=condition["phrase"],byteRanges=spans)


def resolve(request,project,invoke,turn,preview,*,example,trace):
    if not guard.MARKER.search(request):
        return shared.resolve(request,project,invoke,turn,preview,example=example,trace=trace)
    need(not example,"E_OPTIONS")
    seen=[]
    def inspect():
        result=preview()
        seen.append(result)
        return result
    def exchange(messages,spec):
        if trace.get("retry") is None:
            return turn(messages,spec)
        proposal,=seen
        scoped="condition" in proposal["evidence"]
        if scoped:
            content,fields=INSTRUCTION+request,schema(request)
        else:
            content,fields=shared.prompt(request),shared.schema(request)
        need(len(messages)==6 and "quotes" not in trace,"E_TRIGGER")
        raw=turn([*messages[:-1],dict(role="user",content=content)],fields)
        result=verify(request,proposal,raw) if scoped else shared.verify(request,proposal,raw,invoke)
        trace.update(quotes=result,scopeRetry=scoped)
        if not result["rule"] and result["status"]!="unknown":
            return "{}"
        name=trace["catalog"]["기준"][result["rule"]-1] if result["rule"] else "모름"
        return core.wire(dict(사용처=trace["first"]["role"],기준=name))
    return base.resolve(request,project,invoke,exchange,inspect,example=False,trace=trace)
