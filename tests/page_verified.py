"""Offline drill-down. Each denominator is reconstructed from the trial sessions."""
from html import escape
from collections import Counter
from decimal import Decimal
import sys
from build_verified import ROOT,BASE,digest
from check_frames import read,driver
from editor_verified import t

VIEW=BASE/"OMNIS_성공당비용.html"
WIDTHS=[360,1080]
GROUPS={"open":"스스로 위치 찾기","located":"사용자가 위치 지정","ask":"보류가 필요한 요청"}
HTML="""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>옴니스 · 성공 한 건의 비용</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f4ed;color:#172f35;font:16px/1.6 'Malgun Gothic',sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:956px;margin:auto;padding:36px 20px}header{color:#fff;background:#143e44;padding:26px 30px;border-radius:18px}
header small{color:#bdedcf;font-weight:700;letter-spacing:1px}p{margin:.45rem 0}h1{font-size:clamp(22px,4vw,34px);margin:6px 0}
h2{font-size:19px;margin:0 0 6px}h3{margin:4px 0;font-size:16px}small,footer{font-size:14px}
nav,.cards{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0}
label{font-size:14px;font-weight:bold}select{display:block;width:100%;padding:11px;border:1px solid #9bafaf;border-radius:9px;background:white;margin-top:4px;color:inherit;font:inherit}
article,details{padding:20px;background:white;border:1px solid #d6dfdc;border-radius:15px}
article:nth-child(2){border-top:4px solid #3266a0}article:first-child{border-top:4px solid #087460}
strong{font-size:30px;letter-spacing:-1px}article b{color:#076b5a}article:nth-child(2) b{color:#29588c}
meter{display:block;width:100%;height:15px}dl{margin:9px 0;display:grid;grid-template-columns:auto 1fr;gap:0 10px}
dd{text-align:right;margin:0;font-variant-numeric:tabular-nums}dt,dd{border-bottom:1px solid #e3ebe8;padding:4px 0}
.cost{font-size:15px;padding:10px 12px;background:#eef5f2;margin:6px 0 12px;border-radius:10px}.fail{color:#993a1a}
details{margin:10px 0;padding:14px 18px}summary{font-weight:bold;cursor:pointer}footer{margin:15px 0;color:#40585b}
select:focus-visible,summary:focus-visible{outline:3px solid #b87417} [hidden]{display:none}
@media(max-width:640px){nav,.cards{grid-template-columns:minmax(0,1fr);gap:10px}main{padding:14px}header,article{padding:16px}dl{font-size:15px}}
</style><main>
<header><small>OMNIS　/　AI 편집 124　·　재검수 17</small>
<h1>정확히 끝낸 한 건에 얼마가 들었나</h1>
<p>12개 요청을 두 번씩 시도했습니다. 조건을 먼저 검사했을 때 한 건당 시간은 0.28초 줄고, 정확한 완료는 한 번 줄었습니다. 기본값은 유지합니다.</p></header>
<nav><label>비교 대상<select id="group">@GROUPS@</select></label><label>요청별로 보기<select id="task"></select></label></nav>
<div id="result" aria-live="polite">@PANELS@</div>
<details><summary>왜 비용을 전부 더하나요?</summary>
<p>예를 들어 두 번 중 한 번만 성공했다면 두 번에 쓴 시간 전체가 성공 한 건의 비용입니다. 탐색부터 실패, 재시도, 빌드와 최종 검증까지 포함했습니다. 괄호 안은 전체 시간 중 실패에 든 몫입니다.</p>
<p>모델 입출력은 대화 중 다시 보낸 내용도 셉니다. 도구 호출은 모델의 선택 횟수이며 내부 빌드는 따로 셌습니다. 금액은 확인할 수 없습니다. 모델 적재와 사후 재검수는 제외했습니다.</p></details>
<details><summary>오답과 여러 정답을 구별했나요?</summary>
<p>새 실행기로 당시 128회와 응답 257개를 재생했습니다. 허용한 구현 18건을 받아들였고 역할이 다른 동명 함수 12건과 실행 결과까지 같지만 범위를 벗어난 변경 6건을 거절했습니다.</p>
<p>보류 요청에서는 저장 없이 질문해야 맞습니다. 명확한 변경에서는 질문으로 끝나면 실패입니다. 두 집단은 합치지 않았습니다. 조건 검사가 ‘이미 정해졌어’를 ‘미정’으로 읽은 사례는 위치를 스스로 찾는 6번입니다.</p></details>
<footer>🔴T3 [AI 생성] 합성 과제 · 16개 프로젝트 · 로컬 Qwen2.5 Coder 7B<br>
기존 실험에서 측정한 비용입니다. 재생에서는 모델을 새로 부르지 않았습니다. 정수 한 곳 변경 외의 작업 성능은 확인되지 않았습니다.</footer>
</main><script>
const g=document.querySelector('#group'),sel=document.querySelector('#task'),panels=[...document.querySelectorAll('section')];
function display(){for(const p of panels)p.hidden=p.id!==sel.value}
function change(){sel.replaceChildren();for(const p of panels)if(p.dataset.group===g.value)sel.add(new Option(p.dataset.name,p.id));display()}
g.onchange=change;sel.onchange=display;change()
</script></html>"""


def card(batch,arm,hold):
    runs=[r for r in batch if r["arm"]==arm]
    done=sum(r["ok"] for r in runs)
    n=len(runs)
    values=Counter()
    for r in runs:
        values.update(r["stats"])
    def seconds(fail=False):
        return sum(Decimal(str(r["stats"]["ms"])) for r in runs if not fail or not r["ok"])/1000
    def price(value,unit):
        return f"{value/done:,.2f}{unit}" if done else "산출 불가"
    title="조건 선행 검사" if arm=="split" else "기존 방식"
    what="올바른 보류" if hold else "정확한 완료"
    summary=f'<article><h2>{title}</h2><b>{what}　<strong>{done}/{n}</strong>　{100*done/n:.1f}%</b>'
    summary+=f'<meter max="{n}" value="{done}" aria-label="{what}"></meter>'
    score=price(seconds(),"초")
    summary+=f'<div class="cost">전체 <b>{seconds():.2f}초</b> <span class="fail">(실패 {seconds(True):.2f}초)</span><br>÷ {done}건　→　<b class="score">{score}</b></div>'
    summary+='<h3>'+what+' 한 건당</h3><dl>'
    for label,key,unit in [("입력","input","토큰"),("출력","output","토큰"),("도구 호출","tools","회")]:
        summary+=f"<dt>{label}</dt><dd>{price(values[key],unit)}</dd>"
    summary+='</dl><h3>모든 시도의 합계</h3><dl>'
    for label,key in [("입력 / 출력",None),("도구 / 그중 조회","tools"),("내부 빌드","builds"),("편집 재시도","retries")]:
        val=f'{values[key]:,}회' if key else f'{values["input"]:,} / {values["output"]:,}'
        if key=="tools":
            val+=f' / {values["lookups"]}회'
        summary+=f'<dt>{label}</dt><dd>{val}</dd>'
    return summary+f'<dt>잘못 저장</dt><dd>{sum(r["wrong"] for r in runs)}회</dd></dl></article>'


def render():
    a=read(t.OUT/"accounting.json")
    proof=read(BASE/"editor.json")
    assert proof["historicalCostsOnly"] and proof["newModelCalls"]==0
    requests=read(t.SUITE)["cases"]
    panels=[]
    for g,group in GROUPS.items():
        rows=[r for r in a["sessions"] if r["group"]==g]
        numbers=sorted({r["case"] for r in rows})
        for num in [0]+numbers:
            batch=[r for r in rows if not num or r["case"]==num]
            name=f"요청 {num}번" if num else f"전체 {len(numbers)}개 요청"
            msg=escape(requests[num-1]["steps"][0]["request"]) if num else {
                "open":"위치 단서 없이 요청했습니다. 변경하지 않고 질문으로 끝난 시도도 실패에 포함합니다.",
                "located":"사용자가 위치를 지정한 요청입니다. 위치를 스스로 찾는 과제와 구분합니다.",
                "ask":"저장하지 않고 질문하면 통과합니다. 이 결과는 변경 완료율에 더하지 않습니다."}[g]
            cards="".join(card(batch,arm,g=="ask") for arm in t.ARMS)
            panels.append(f'<section hidden id="{g}{num}" data-group="{g}" data-name="{name}"><p>{msg}</p><div class="cards">{cards}</div></section>')
    choices="".join(f'<option value="{g}">{label}</option>' for g,label in GROUPS.items())
    return HTML.replace("@GROUPS@",choices).replace("@PANELS@","".join(panels)).encode()


def check():
    from playwright.sync_api import sync_playwright
    errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                             headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
        for size in WIDTHS:
            tab.set_viewport_size(dict(width=size,height=980))
            tab.goto(VIEW.as_uri())
            for group,number in zip(GROUPS,[12,4,16]):
                tab.select_option("#group",group)
                assert tab.locator("#task option").count()==number+1
                for idx in range(number+1):
                    tab.select_option("#task",index=idx)
                    assert tab.locator("section:visible").count()==1
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    section=tab.locator("section:visible")
                    name=section.get_attribute("id")
                    task=int(name.removeprefix(group))
                    batch=[r for r in read(t.OUT/"accounting.json")["sessions"] if r["group"]==group and (not task or task==r["case"])]
                    for i,arm in enumerate(t.ARMS):
                        selected=[r for r in batch if r["arm"]==arm]
                        ok=sum(r["ok"] for r in selected)
                        assert section.locator("strong").nth(i).inner_text()==f"{ok}/{len(selected)}"
                        price=section.locator(".score").nth(i).inner_text()
                        if ok:
                            assert abs(float(price[:-1])-sum(r["stats"]["ms"] for r in selected)/1000/ok)<.00501
                        else:
                            assert price=="산출 불가"
            tab.select_option("#group","open")
            tab.screenshot(path=str(ROOT/"build"/f"verified-{size}.png"))
            for d in tab.locator("summary").all():
                d.click()
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                d.click()
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,panels=35,cards=70,external=0,view=digest(VIEW))


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    if "--screen" in sys.argv:
        data=check()
        p=BASE/"screen.json"
        if not p.exists():
            driver.sealed(p,data)
        assert read(p)==data
        print(data)
    else:
        content=render()
        if not VIEW.exists():
            VIEW.write_bytes(content)
        assert VIEW.read_bytes()==content
        print(digest(VIEW))
