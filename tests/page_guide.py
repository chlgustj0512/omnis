"""Drill into one task at a time, with denominators and real failures visible."""
from html import escape
import sys
import trial_guide as t
from page_grounding import n

VIEW=t.OUT/"OMNIS_편집안내.html"
NAMES=["직접 조회","후보 안내","반복 안내","전체 이름"]
TOP="""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 실제로 끝낸 변경과 비용</title><style>
*{box-sizing:border-box}body{margin:0 auto;background:#f3f5f6;color:#16324b;font:16px/1.65 "Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main,header>div{max-width:1050px;margin:auto;padding:22px}header{background:#123248;color:white}
header small{color:#8ff4eb}h1{margin:8px 0 0;font-size:clamp(24px,4vw,34px);line-height:1.4}
h2{font-size:21px;margin:25px 0 10px}section h2{margin-top:6px}
p{margin:4px 0 10px}header p{max-width:48em;color:#d8eaf2;margin-top:12px}
nav{display:flex;flex-wrap:wrap;gap:9px}a{color:#065a72;font-weight:bold;text-decoration:none;background:#def0f4;padding:6px 10px;border-radius:5px}
section,details{background:white;border-radius:14px;padding:14px 18px;border:1px solid #dce3e7;margin-bottom:10px}
table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:6px;border-bottom:1px solid #dfe8ee}th:first-child,td:first-child{text-align:left}
aside{font-size:14px;color:#436078;margin-top:12px}summary{cursor:pointer}summary b{margin-right:12px;color:#146977}
.labels{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;text-align:center;margin-top:12px}
.labels span{font-size:13px;padding:4px;background:#edf1f5;border-radius:6px}
.labels .ok{background:#dbf6eb;color:#075542}.labels .bad{background:#fee3db;color:#922a20}
.compare{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}.compare article{padding:12px;background:#f4f8fa;border-radius:9px;min-width:0}
small{color:#46667a}h3{font-size:16px;margin:0}ol{padding-left:18px}li{margin-bottom:8px}
code{white-space:pre-wrap;font:14px/1.5 Consolas,"Malgun Gothic",sans-serif}
footer{padding:16px 0;font-size:14px}#open{margin-top:15px}
@media(max-width:680px){body{font-size:14px}main,header>div{padding:12px}section,details{padding:10px}
td,th{font-size:12px;padding:6px 1px}table{table-layout:fixed}th:first-child{width:27%}.compare{grid-template-columns:1fr}
.labels{grid-template-columns:1fr 1fr;gap:4px}h2{font-size:18px}.labels span{font-size:12px}}
</style><header><div><small>OMNIS　 /　 AI 편집 118　 /　 로컬 실험</small><h1>사용자가 위치를 알려 주지 않아도<br>얼마나 정확히 바꿨을까?</h1>
<p>같은 과제를 네 방식으로 진행했습니다. 후보 안내에 반복 조회 설명을 덧붙이거나, 전체 함수 이름을 받아들일 때 어떤 차이가 있는지 비교해 보세요.</p></div></header>
<main><nav><a href="#open">직접 찾기</a><a href="#located">위치 지정</a><a href="#ask">되묻기</a></nav>"""


def outcome(r):
    v=r["verdict"]
    if v["complete"]:
        return "ok","완료"
    if v["saved"]:
        return "bad","잘못 저장"
    if v["asked"]:
        return ("ok","적절한 보류") if r["group"]=="ask" else ("","보류")
    return "",{"limit":"횟수 소진","rejected":"수정 거절"}.get(r["status"],"미완료")


def card(label,r):
    costs=r["stats"]
    steps=[]
    for step in r["turns"]:
        cmd=step["action"]
        s=step["result"]
        desc={"ask":"되묻기","source":"원문 조회","list":"목록 조회","edit":"수정 제안"}.get((cmd or {}).get("tool"),"형식 오류")
        if cmd and cmd["tool"]=="edit":
            desc+=f' · {cmd["target"]} · {cmd["at"]}번째 · {cmd["old"]} → {cmd["new"]}'
        detail=""
        if type(s) is list:
            detail=f"전체 {len(s)}곳"
        if type(s) is dict:
            detail=s.get("question") or s.get("확인필요") or s.get("error") or ""
            if "편집후보" in s:
                detail=s["변경"]+" 변경 · "+s["보호"]+" 보호 · "+", ".join(x["target"]+" "+x["함수"] for x in s["편집후보"])
                if "다음선택" in s:
                    detail+=" · "+s["다음선택"]
            if s.get("status")=="saved":
                c=s["change"]
                detail="저장한 위치 "+c["alias"]+"::"+c["function"]+" · s"+str(c["site"])
        steps.append(f"<li>{escape(desc)}<br><small>{escape(detail)}</small></li>")
    v=r["verdict"]
    check=""
    if v["saved"]:
        check="동작 "+("일치" if v["behavior"] else "불일치")+" · 범위 "+("일치" if v["scope"] else "불일치")
    return f"""<article><h3>{label} · {outcome(r)[1]}</h3>
<small>입력 {costs["input"]:,} · 출력 {costs["output"]:,} · {n(costs["ms"]/1000)}초<br>
도구 {costs["tools"]}회 · 실행기 {costs["native"]}회 · 재빌드 {costs["builds"]}회</small>
<ol>{"".join(steps)}</ol><b>{check}</b></article>"""


def render():
    results=t.read(t.OUT/"accounting.json")["results"]
    audit=t.read(t.OUT/"audit.json")
    cases=t.read(t.SUITE)["cases"]
    trace={(r["project"],r["arm"]):r for r in t.lines(t.LOG)}
    parts=[TOP]
    for group,title in zip(t.GROUPS,["직접 위치를 찾는 변경","위치를 지정한 변경","정보가 부족한 요청"]):
        rows=[results[group][arm] for arm in t.ARMS]
        parts.append(f'<section id="{group}"><h2>{title} · {t.GROUPS[group]}건</h2><table><tr><th>측정 항목</th>')
        parts.extend("<th>"+label+"</th>" for label in NAMES)
        parts.append("</tr>")
        def cells(label,items):
            parts.append("<tr><td>"+label+"</td>"+"".join(f"<td>{x}</td>" for x in items)+"</tr>")
        cells("적절한 보류" if group=="ask" else "정확한 완료",[f'<b>{x["completed"]}/{x["all"]}</b>' for x in rows])
        cells("잘못된 저장",[x["wrongSave"] for x in rows])
        cells("전체 시간",[n(x["totals"]["ms"]/1000)+"초" for x in rows])
        cells("실패 시간",[n(audit["groups"][group+"/"+arm]["failed_ms"]/1000)+"초" for arm in t.ARMS])
        parts.append('</table>')
        if group!="ask":
            parts.append('<aside>성공 한 건당 비용 · 전체 시도와 최종 검증을 모두 포함합니다.</aside><table><tr><th>측정 항목</th>')
            parts.extend("<th>"+label+"</th>" for label in NAMES)
            parts.append("</tr>")
            for k,label in [("ms","경과 시간"),("input","입력 토큰"),("output","출력 토큰"),("modelCalls","모델 응답"),("tools","도구 선택"),("native","실행기 호출")]:
                cells(label,["산출 불가" if not x["perSuccess"] else
                             n(x["perSuccess"][k]/1000)+"초" if k=="ms" else n(x["perSuccess"][k]) for x in rows])
            parts.append("</table>")
        parts.append('<aside>요청을 펼치면 각 방식이 고른 도구와 실제 검사 결과를 볼 수 있습니다.</aside></section>')
        for i,c in enumerate(cases):
            if c["group"]!=group:
                continue
            items=[trace[i,a] for a in t.ARMS]
            badges="".join(f'<span class="{outcome(r)[0]}">{name} · {outcome(r)[1]}</span>' for name,r in zip(NAMES,items))
            parts.append(f'<details><summary><b>{i+1:02d}</b>{escape(c["steps"][0]["request"])}<div class="labels">{badges}</div></summary>')
            parts.append('<div class="compare">'+"".join(card(k,r) for k,r in zip(NAMES,items))+'</div></details>')
    parts.append('<footer>🔴T3 [AI 생성] 합성 과제 20개 · 로컬 모델 한 종류 · 각 방식 한 번씩. 실제 금액은 확인할 수 없습니다. 질문과 위치 지정 결과는 직접 찾기 완료율에 넣지 않았습니다.</footer></main></html>')
    return "\n".join(parts).encode()


if __name__=="__main__":
    data=render()
    if not VIEW.exists():
        VIEW.write_bytes(data)
    assert VIEW.read_bytes()==data
    print(t.digest(VIEW))
