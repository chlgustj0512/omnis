"""Generate a self-contained table and individually inspectable evidence."""
import html, json
import trial_reach as t

def page():
    report=t.read(t.OUT/"accounting.json")
    cases=t.read(t.SUITE)["cases"]
    rows=t.lines(t.LOG)
    heading=["위치를 주지 않은 변경","위치 지정","질문이 필요한 요청"]
    parts=['''<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>옴니스 · 함께 쓰는 계산</title>
<style>
body{margin:auto;max-width:960px;padding:3vw;background:#f4f6fa;color:#16243c;font:16px/1.7 "Malgun Gothic",sans-serif}
h1{font-size:clamp(25px,5vw,40px);line-height:1.3}h2{font-size:22px;margin:27px 0 12px}h3{font-size:17px}
p{max-width:54em}small{color:#495971}details,section{border-radius:13px;padding:14px 20px;background:white;margin:9px 0;border:1px solid #dae0ed}
summary{cursor:pointer;font-weight:bold}strong{color:#00665a}b{color:#a72d1a}
article{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
pre{white-space:pre-wrap;font:14px/1.5 monospace;overflow-wrap:anywhere;margin:5px 0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:6px 1vw;border-bottom:1px solid #e1e4ef}td:first-child,th:first-child{text-align:left}
@media(max-width:620px){article{display:block}body{font-size:14px}section,details{padding:10px}th,td{padding:5px}}
</style><main><small>OMNIS　 /　 AI 편집 실험 116　 /　 로컬 합성 표본 12건</small>
<h1>함께 쓰는 계산을 지켰을까?</h1>
<p>상세 항목을 열면 실제 요청과 모델이 고른 도구를 볼 수 있습니다. 양쪽 모두 앱과 직접 호출표를 볼 수 있고, 추가 조회 방식에는 한 단계 위의 호출자와 공개 사용처가 함께 나옵니다.</p>''']
    labels=dict(direct="직접 호출표",expand="추가 조회")
    for group,title in zip(t.GROUPS,heading):
        a,b=[report["results"][group][arm] for arm in t.ARMS]
        parts.append(f'<h2>{title} · {a["all"]}건</h2>')
        if group=="open":
            parts.append('<section><table><tr><th>측정 항목</th><th>직접 호출표</th><th>추가 조회</th></tr>')
            for label,key,div in [("성공 건수",None,1),("입력 토큰 / 성공","input",1),("출력 토큰 / 성공","output",1),
                                  ("도구 선택 / 성공","tools",1),("실행기 호출 / 성공","native",1),("초 / 성공","ms",1000)]:
                def cell(x):
                    return str(x["completed"]) if not key else ("산출 불가" if not x["perSuccess"] else
                           f'{x["perSuccess"][key]/div:,.2f}'.rstrip("0").rstrip("."))
                parts.append(f'<tr><td>{label}</td><td>{cell(a)}</td><td>{cell(b)}</td></tr>')
            parts.append('</table><small>실패와 재시도, 빌드와 검증 비용을 합쳐 성공 건수로 나눴습니다. 실제 금액은 확인할 수 없습니다.</small></section>')
        else:
            parts.append(f'<p>직접 호출표 {a["completed"]}건 · 추가 조회 {b["completed"]}건 {"보류" if group=="ask" else "성공"}</p>')
        for i,case in enumerate(cases):
            if case["group"]!=group:
                continue
            request=html.escape(case["steps"][0]["request"])
            left,right=[next(r for r in rows if r["project"]==i and r["arm"]==arm) for arm in t.ARMS]
            def status(row):
                v=row["verdict"]
                if v["complete"]:
                    return "<strong>완료</strong>"
                if v["saved"]:
                    return "<b>잘못된 저장</b>"
                if v["asked"]:
                    return "<strong>적절한 보류</strong>" if group=="ask" else "보류"
                return "미완료"
            parts.append(f'<details><summary>{i+1:02d}　{status(left)} / {status(right)}　·　{request[:24]}…</summary><p>{request}</p><article>')
            for row in (left,right):
                s=row["stats"]
                parts.append(f'<div><h3>{labels[row["arm"]]}　{status(row)}</h3><small>입력 {s["input"]:,} · 출력 {s["output"]:,} · {s["ms"]/1000:.2f}초</small>')
                for k,tur in enumerate(row["turns"],1):
                    reply=html.escape(json.dumps(json.loads(tur["reply"]["answer"]),ensure_ascii=False))
                    v=tur["result"]
                    event=html.escape(v.get("error",tur["event"]) if isinstance(v,dict) else tur["event"])
                    parts.append(f'<pre>{k}. {reply}</pre><small>{event}</small>')
                if row["verdict"]["saved"]:
                    parts.append('<p>사본의 두 사용처와 보호 기능을 입력 7개로 검산하고 비동기 결과 3개를 대조했습니다.</p>')
                parts.append('</div>')
            parts.append('</article></details>')
    parts.append('<p>🔴T3 [AI 생성] 합성 사례입니다. 모델 한 종류와 사례당 한 번의 관찰로, 일반적인 우열을 판단할 수 없습니다. 저장은 모두 임시 사본에 한정했습니다.</p></main></html>')
    return "\n".join(parts).encode()

if __name__=="__main__":
    dest=t.OUT/"OMNIS_함께쓰는계산.html"
    dest.write_bytes(page())
    assert dest.read_bytes()==page() and page().count(b"<details>")==12
    print(t.digest(dest))
