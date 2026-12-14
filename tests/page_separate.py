"""Offline, paired drill-down from task denominators to observed tool decisions."""
from html import escape
import trial_separate as t
from page_guide import TOP,card,outcome,n

VIEW=t.OUT/"OMNIS_편집비교.html"
LABELS=["기존","분리"]
INTRO=TOP.split("<header>")[0].replace("width:27%","width:40%")+"""<header><div>
<small>OMNIS　 /　 AI 편집 119　 /　 로컬 실험</small>
<h1>위치를 알려 주지 않은 변경<br>몇 건을 정확히 끝냈을까?</h1>
<p>기존 방식은 조회와 수정에 같은 양식을 씁니다. 분리 방식은 조회할 때 수정 칸을 없앴습니다.
두 방식 모두 같은 후보를 보고 같은 검사를 통과해야 합니다.</p></div></header>
<main><nav><a href="#open">직접 찾기</a><a href="#located">위치 지정</a><a href="#ask">되묻기</a></nav>"""


def render():
    data=t.read(t.OUT/"accounting.json")
    cases=t.read(t.SUITE)["cases"]
    trace={(r["project"],r["seed"],r["arm"]):r for r in t.lines(t.LOG)}
    parts=[INTRO]
    def cells(label,items):
        parts.append("<tr><td>"+label+"</td>"+"".join(f"<td>{x}</td>" for x in items)+"</tr>")
    def head():
        parts.append("<table><tr><th>측정 항목</th><th>기존</th><th>분리</th></tr>")
    for group,title in zip(t.GROUPS,["직접 찾기","위치 지정","되물어야 하는 요청"]):
        scores=data["groups"][group]
        rows=[scores[arm] for arm in t.ARMS]
        parts.append(f'<section id="{group}"><h2>{title} · 요청 {t.GROUPS[group]}건을 두 번씩</h2>')
        head()
        cells("적절한 보류" if group=="ask" else "정확한 완료",
              [f'<b>{x["done"]}/{x["count"]}회 · {n(100*x["rate"])}%</b>' for x in rows])
        for j,seed in enumerate(t.SEEDS,1):
            cells(f"{j}회차",[f'{s["done"]}/{s["count"]}건' for s in [x["bySeed"][str(seed)] for x in rows]])
        cells("두 번 다 성공",[f'{len(x["byTask"]["2"])}/{t.GROUPS[group]}건' for x in rows])
        cells("한 번만 성공",[f'{len(x["byTask"]["1"])}/{t.GROUPS[group]}건' for x in rows])
        cells("잘못된 저장",[x["wrong"] for x in rows])
        if group!="ask":
            cells("불필요한 보류",[x["questions"] for x in rows])
            cells("목록만 조회",[x["listOnly"] for x in rows])
        cells("기록된 시간" if group=="ask" else "전체 시간",[n(x["totals"]["ms"]/1000)+"초" for x in rows])
        cells("그중 실패 시간",[n(x["failed"]["ms"]/1000)+"초" for x in rows])
        parts.append("</table>")
        if group=="ask":
            parts.append("<aside>18번의 두 번째 분리 시험에서 중단된 추가 호출 두 번은 비용 확인이 불가능합니다. 이 집단의 시간은 기록된 부분만 표시합니다.</aside>")
        if group!="ask":
            parts.append("<h2>정확히 끝낸 한 건당 비용</h2><p>첫 요청부터 마지막 검사까지 걸린 전체 비용을 성공 횟수로 나눴습니다. 실패와 재시도도 포함됩니다.</p>")
            head()
            for key,label in [("ms","시간"),("input","입력 토큰"),("output","출력 토큰"),("modelCalls","모델 응답"),
                              ("tools","도구 선택"),("validCalls","형식 통과"),("lookups","조회"),("native","실행기 호출"),("builds","빌드")]:
                cells(label,["산출 불가" if not x["perSuccess"] else
                             n(x["perSuccess"][key]/1000)+"초" if key=="ms" else n(x["perSuccess"][key]) for x in rows])
            parts.append("</table>")
        parts.append("<aside>요청을 누르면 실제로 고른 도구와 검사 결과를 볼 수 있습니다. 두 회차는 모델의 난수 시작값과 비교 순서를 바꿨습니다.</aside></section>")
        for i,c in enumerate(cases):
            if c["group"]!=group:
                continue
            batch=[(f"{j}차 {label}",trace[i,seed,arm]) for j,seed in enumerate(t.SEEDS,1)
                   for label,arm in zip(LABELS,t.ARMS)]
            badges="".join(f'<span class="{outcome(r)[0]}">{name} · {outcome(r)[1]}</span>' for name,r in batch)
            parts.append(f'<details><summary><b>{i+1:02d}</b>{escape(c["steps"][0]["request"])}<div class="labels">{badges}</div></summary>')
            parts.append('<div class="compare">'+"".join(card(label,r) for label,r in batch)+'</div></details>')
    parts.append("""<footer>🔴T3 [AI 생성] 합성 요청 20건 · Qwen2.5 Coder 7B · 정수 한 곳 변경 · 총 80회.
위치 지정과 적절한 보류는 직접 찾기에서 제외했습니다. 도구 선택에는 형식 오류도 포함합니다.
공통 모델 준비와 사후 재현 검사는 별도입니다. 두 번째 회차 시작 시 전송 검사가 멈춰 되묻기 18번의 분리 방식 두 호출은 비용 확인이 불가능합니다. 위치 미지정·지정 변경에는 영향이 없습니다. 실제 금액은 확인할 수 없습니다.</footer></main></html>""")
    return "\n".join(parts).encode()


if __name__=="__main__":
    data=render()
    if not VIEW.exists():
        VIEW.write_bytes(data)
    assert VIEW.read_bytes()==data
    print(t.digest(VIEW))
