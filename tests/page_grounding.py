"""Local drilldown. Each card uses the recorded requests and actual chosen actions."""
from html import escape
from json import loads,dumps
import trial_grounding as t

VIEW=t.OUT/"OMNIS_사용처확인.html"
LABELS=["직접 조회","저장 전 확인","후보 안내"]
HEAD="""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>옴니스 · 사용처 확인</title>
<style>
*{box-sizing:border-box}body{margin:auto;background:#f4f6f7;color:#132d3a;font:16px/1.65 "Malgun Gothic",sans-serif;word-break:keep-all}
main,header>div{max-width:990px;padding:24px;margin:auto}
header{color:#fff;background:#123347}h1{font-size:clamp(24px,4vw,34px);margin:6px 0 10px;line-height:1.35}
header small{color:#95eedf}header p{max-width:45em;color:#d4e5ee}p{margin:4px 0 10px}
h2{font-size:21px;line-height:1.45;margin:24px 0 12px}h3{font-size:16px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid #e3e7eb;padding:7px 6px}th:first-child,td:first-child{text-align:left}
section,details{background:#fff;border-radius:14px;border:1px solid #dbe4e9;padding:14px 18px;margin:8px 0}
summary{cursor:pointer;display:grid;grid-template-columns:1fr auto;gap:12px;align-items:center}
small{color:#4d6070} summary span{font-weight:bold}small.note{display:block;margin:12px 0}
article{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
article>div{border-top:2px solid #b8cbd8;margin-top:13px;overflow-wrap:anywhere;min-width:0}
pre{white-space:pre-wrap;font:13px/1.65 Consolas,"Malgun Gothic",monospace;color:#26465a;background:#eef3f7;border-radius:8px;padding:8px}
em{font-style:normal;font-size:13px;padding:3px 8px;border-radius:5px;background:#edf0f3;color:#425669;display:inline-block;margin-left:5px}
.ok{background:#d7f3e9;color:#095442}.bad{background:#fde2d6;color:#872f17}footer{font-size:14px;margin-top:20px}
@media(max-width:680px){main,header>div{padding:12px}body{font-size:14px}summary,article{display:block}
section,details{padding:10px}em{margin:6px 5px 0 0}td,th{font-size:12px;padding:6px 1px}table{table-layout:fixed}th:first-child{width:30%}}
</style><header><div><small>OMNIS　 /　 AI 편집 117　 /　 합성 과제</small><h1>어느 쪽을 고치라는 뜻일까?</h1>
<p>같은 값을 가진 두 사용처를 두고, 수정 장소를 얼마나 정확히 찾는지 비교했습니다. 아래 요청을 누르면 모델의 도구 선택과 사본 검사 결과를 볼 수 있습니다.</p></div></header><main>"""

def n(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".")

def render():
    info=t.read(t.OUT/"accounting.json")
    rows=t.lines(t.LOG)
    cases=t.read(t.SUITE)["cases"]
    def outcome(row):
        v=row["verdict"]
        if v["complete"]:
            return '<em class="ok">완료</em>'
        if v["saved"]:
            return '<em class="bad">잘못된 저장</em>'
        if v["asked"]:
            if row["group"]=="ask":
                return '<em class="ok">적절한 보류</em>'
            return '<em>보류</em>'
        return '<em>미완료</em>'
    parts=[HEAD]
    for group,title in zip(t.GROUPS,["직접 위치를 찾는 변경","사용자가 위치를 알려 준 변경","다시 물어야 하는 요청"]):
        results=[info["results"][group][arm] for arm in t.ARMS]
        parts.append(f'<h2>{title} · {t.GROUPS[group]}건</h2><section><table><tr><th>측정 항목</th>')
        parts.extend("<th>"+x+"</th>" for x in LABELS)
        parts.append("</tr><tr><td>"+("적절한 보류" if group=="ask" else "정확한 완료")+"</td>")
        parts.extend(f'<td><b>{v["completed"]}/{v["all"]}</b></td>' for v in results)
        parts.append('</tr><tr><td>잘못된 저장</td>'+"".join(f'<td>{v["wrongSave"]}건</td>' for v in results)+'</tr>')
        if group!="ask":
            for label,key in [("입력 토큰","input"),("출력 토큰","output"),("모델 응답","modelCalls"),
                              ("실행기 호출","native"),("경과 시간","ms")]:
                parts.append(f'<tr><td>{label}</td>')
                for v in results:
                    s=v["perSuccess"]
                    cell="산출 불가" if not s else n(s[key]/1000)+"초" if key=="ms" else n(s[key])
                    parts.append(f'<td>{cell}</td>')
                parts.append('</tr>')
        parts.append('</table>')
        if group!="ask":
            parts.append('<small class="note">토큰·호출·시간은 실패한 시도와 마지막 검증까지 합쳐 정확히 끝낸 한 건당으로 계산했습니다.</small>')
        parts.append('</section><small>왼쪽부터 직접 조회 · 저장 전 확인 · 후보 안내</small>')
        for i,case in enumerate(cases):
            if case["group"]!=group:
                continue
            items=[next(x for x in rows if (x["project"],x["arm"])==(i,arm)) for arm in t.ARMS]
            parts.append(f'<details><summary><span>{i+1:02d}　{escape(case["steps"][0]["request"])}</span><div>'+
                         "".join(map(outcome,items))+'</div></summary><article>')
            for label,r in zip(LABELS,items):
                s=r["stats"]
                parts.append(f'<div><h3>{label} {outcome(r)}</h3><small>입력 {s["input"]:,} · 출력 {s["output"]:,} · {s["ms"]/1000:.2f}초</small>')
                for j,step in enumerate(r["turns"],1):
                    answer=escape(dumps(loads(step["reply"]["answer"]),ensure_ascii=False))
                    x=step["result"]
                    msg=step["event"]
                    if isinstance(x,dict):
                        msg=x.get("question",x.get("error",x.get("확인필요",msg)))
                        if "편집후보" in x:
                            msg=x["변경"]+" · 후보 "+", ".join(y["target"] for y in x["편집후보"])
                    parts.append(f'<pre>{j}. {answer}</pre><small>{escape(msg)}</small>')
                if r["verdict"]["saved"]:
                    v=r["verdict"]
                    parts.append(f'<p>동작 {"일치" if v["behavior"] else "불일치"} · 변경 범위 {"일치" if v["scope"] else "불일치"}</p>')
                parts.append('</div>')
            parts.append('</article></details>')
    parts.append('<footer>🔴T3 [AI 생성] 18개 합성 프로젝트 · 같은 로컬 모델 한 종류 · 방식별 1회. 실험용 사본만 변경했습니다. 실제 금액은 확인할 수 없습니다.</footer></main></html>')
    return "\n".join(parts).encode()


if __name__=="__main__":
    data=render()
    assert data.count(b"<details>")==18
    if not VIEW.exists():
        VIEW.write_bytes(data)
    assert VIEW.read_bytes()==data
    print(t.digest(VIEW))
