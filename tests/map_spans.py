"""A static, expandable, offline view. All examples and counts come from the traces."""
from html import escape
from run_spans import t
from trial_spans import *
import lookup_spans as other
PAGE=OUT/"OMNIS_원문위치.html"
NAMES={"phrases":"기존 구절 검사","spans":"구간 확인과 연결 표현"}
def fmt(x):return f"{x:,.2f}"
def outcome(r):
    if r["complete"]:return "정확히 완료"
    if r["saved"]:return "잘못 저장"
    if r.get("answered"):return "필요한 질문"
    return {"ask-target":"사용처 질문","ask-basis":"기준 질문","disagreement":"모델과 도구의 해석이 달라 보류"}.get(r["reason"],"보류")
def view(folder,title,subtitle):
    cases=read(folder/"trial/cases.json")["cases"]
    records=before.lines(folder/"trial/trials.jsonl")
    turns=before.lines(folder/"trial/responses.jsonl")
    groups=read(folder/"trial.json")["summary"]
    yield f'<h2>{title}</h2><p>{subtitle}</p>'
    for key,heading in (("single","위치를 주지 않은 변경"),("located","위치를 지정한 변경"),("ask","확인이 필요한 요청")):
        yield f'<h3>{heading}</h3><div class="grid">'
        for mode,s in groups[key].items():
            p=s["perSuccess"];tot=s["totals"]
            line=f'{s["asked"] if key=="ask" else s["success"]} / {s["tasks"]}'
            yield f'<article>{NAMES[mode]}<br><strong>{line}건</strong> '+("알맞은 질문" if key=="ask" else "정확히 완료")
            if p:
                yield f'''<p>한 건당 <b>{p["includingSetupMs"]/1000:.2f}초</b> · 실행기 {fmt(p["includingSetupCalls"])}회<br>
                모델 {fmt(p["modelCalls"])}회<br>입력 {fmt(p["inputTokens"])} / 출력 {fmt(p["outputTokens"])}토큰</p>'''
            elif key!="ask":yield "<p>성공당 비용 산출 불가</p>"
            yield f'''<small>전체 {(tot["ms"]+tot["setupMs"])/1000:.2f}초 · 잘못 저장 {s["wrong"]}건</small></article>'''
        yield "</div>"
        for i,case in enumerate(cases):
            if case["group"]!=key:continue
            task=case["steps"][0];q=task["request"]
            pair=sorted((r for r in records if r["project"]==i),key=lambda r:r["route"])
            yield f'<details><summary>{escape(q)}<small>{" → ".join(outcome(r)for r in pair)}</small></summary><div>'
            yield "<b>모델이 실제로 보낸 답</b>"
            for a in turns:
                if a["project"]==i:
                    if a["turn"]==1:yield '<code>'+escape(a["messages"][-1]["content"])+'</code>'
                    yield '<pre>'+escape(a["reply"]["answer"])+'</pre>'
            for r in pair:
                yield f'<p><b>{NAMES[r["route"]]}</b> · {outcome(r)}<br>등록 제외 {r["ms"]/1000:.2f}초 · 실행기 {len(r["calls"])}회 · 입력 {r["inputTokens"]} / 출력 {r["outputTokens"]}토큰</p>'
                if r.get("evidence"):
                    source=r["evidence"]["source"];hit,=source["results"];a,b=hit["byteRange"]
                    change,=r["review"]["plan"]["changes"]
                    yield "<p>요청에서 확인한 네 부분</p>"
                    for piece in r["evidence"]["request"]["results"]:
                        yield "<mark>"+escape(piece["text"])+"</mark> "
                    yield f'<p>실제 변경 · {escape(change["alias"])} · {change["old"]} → {change["new"]}</p>'
                    yield '<code>'+escape(hit["left"])+'<mark>'+escape(hit["text"])+'</mark>'+escape(hit["right"])+'</code>'
                    yield f'<small>펼친 원문의 {hit["start"]["line"]}행 · {a}번 바이트부터 {b}번 직전까지<br>문장 ID {source["scope"]["id"]}</small>'
                if r["saved"]:
                    yield f'<small>독립 실행 {len(r["observed"])}개 결과 · 범위 일치 {str(r["scope"])} · 동작 일치 {str(r["behavior"])}</small>'
            yield "</div></details>"
def render():
    body=['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>옴니스 · 처음 보는 코드의 편집 비용</title><style>
*{box-sizing:border-box}body{font:16px/1.7 "Malgun Gothic",sans-serif;background:#f5f7f3;color:#19383b;max-width:950px;margin:auto;padding:5vw 18px;overflow-wrap:anywhere;word-break:keep-all}
h1{font-size:clamp(25px,4.2vw,38px);letter-spacing:-.055em;line-height:1.3}h2{border-top:2px solid #087462;margin:48px 0 4px;padding-top:24px;font-size:22px}h3{margin:30px 0 8px;font-size:16px}
small{display:block;font-size:13px;color:#476266}article,details{border-radius:12px;border:1px solid #cadcd9;background:white}
article{padding:16px 20px}strong{font-size:28px;color:#076754}summary{padding:15px;cursor:pointer;font-weight:600}summary small{margin:4px 0 0 20px;font-weight:400}
details{margin:8px 0}details>div{padding:4px 18px 20px}mark{background:#ffe5a8;padding:2px 4px}pre,code{display:block;padding:12px;background:#eef4f0;border-radius:5px;font:14px/1.6 Consolas,"Malgun Gothic",monospace;white-space:pre-wrap}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}nav a,a{color:#046c58}nav a{margin-right:14px}a:focus,summary:focus-visible{outline:3px solid #e28f38}
@media(max-width:670px){.grid{grid-template-columns:1fr}body{font-size:15px}article p{margin:6px 0}}
</style><body><b>OMNIS　/　2-3-1-106</b><h1>위치를 알려 주지 않아도<br>요청한 곳을 고쳤을까?</h1>
<p>각 요청을 펼치면 모델의 대답과 두 방식의 결과가 나옵니다. 같은 프로젝트 탐색 비용을 두 방식 모두에 전액 반영했습니다. 실패와 자동 등록, 검산까지 합친 비용을 정확히 끝낸 건수로 나눴습니다.</p>
<nav><a href="#lookup">조회 후 판단</a><a href="#first">첫 시험</a><a href="#scope">시험 범위</a></nav><section id="lookup">''']
    body.extend(view(other.OUT,"두 번째 시험 · 조회 후 판단","모델이 사용처나 호출 관계를 조회하고, 대상과 계산 기준을 선택합니다. 오른쪽 또는 아래쪽 방식은 요청과 코드의 원문 위치를 확인하고 일부 한국어 연결 표현을 더 읽습니다."))
    body.append('</section><section id="first">')
    body.extend(view(OUT,"첫 시험 · 조회 전에도 질문 허용","11건 모두 모델이 조회 전에 적용 기준을 물었습니다. 프로그램을 열기 전이라 두 편집기의 차이를 측정할 수 없었습니다."))
    body.append('''</section><section id="scope"><h2>어디까지 확인했나</h2><p>로컬 Qwen 2.5 Coder 7B가 두 모듈을 연결한 합성 프로젝트에서 정수 한 곳의 변경을 시도했습니다. 다른 표본을 쓴 두 시험의 차이를 조회 순서만의 효과로 볼 수 없습니다. 각 시험 안에서 같은 모델 응답을 공유했습니다. 금액과 사람의 검토 시간은 확인할 수 없습니다. 재시도는 없었습니다.</p><a href="#">처음으로 ↑</a></section></body></html>''')
    return "\n".join(body).encode()
def check():
    from playwright.sync_api import sync_playwright
    urls=[];errors=[]
    with sync_playwright()as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for w in (360,1080):
            page.set_viewport_size(dict(width=w,height=900));page.goto(PAGE.as_uri())
            assert page.locator("details").count()==22
            page.locator("summary").first.click()
            assert page.locator("details[open]").count()==1
            page.screenshot(path=ROOT/"tmp"/f"spans-{w}.png")
            page.locator("details").evaluate_all("items=>items.forEach(el=>el.open=true)")
            assert page.locator("details[open]").count()==22
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert page.locator("pre").count()==33
            assert page.locator("mark").count()==5*sum(1 for r in before.lines(other.LOG) if r.get("evidence"))
        browser.close()
    assert not errors and all(u.startswith("file:") for u in urls)
    return dict(page=digest(PAGE),widths=[360,1080],requests=22,responses=33,external=0)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check()
        driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),result);print(result)
