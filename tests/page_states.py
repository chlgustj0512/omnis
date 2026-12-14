"""Show real result records, not an in-browser imitation of the compiler."""
from html import escape
import sys
from sums_states import read,driver,digest,CODES,SAMPLES
from build_states import ROOT,BASE

VIEW=BASE/"OMNIS_네가지상태.html"
WIDTHS=[360,1080]
HEAD="""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>옴니스 · 0과 없음은 어떻게 다를까?</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f4ee;color:#133638;font:16px/1.65 'Malgun Gothic',sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:960px;margin:auto;padding:36px 22px}h1{font-size:clamp(24px,4vw,38px);margin:8px 0;letter-spacing:-1px;line-height:1.35}
p,h2{margin:6px 0}h2{font-size:20px}small,footer{font-size:14px;color:#476463}
header small{font-weight:bold;letter-spacing:.6px;color:#16665c}
nav{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:24px 0 10px}
button{font:inherit;font-weight:700;cursor:pointer;color:#345350;border:1px solid #becdca;background:white;padding:12px 4px;border-radius:11px}
button[aria-pressed=true]{color:white;background:#135d54;border-color:#135d54}button:focus-visible,summary:focus-visible{outline:3px solid #c77722;outline-offset:2px}
section[hidden]{display:none}section{border:1px solid #ccd8d5;border-radius:16px;background:white;overflow:hidden}
article{padding:22px 24px}aside{background:#123c40;color:white;padding:20px 24px}
aside small{color:#a1ebce}code{display:block;font:bold clamp(16px,3vw,24px)/1.65 Consolas,'Malgun Gothic',monospace;word-break:break-all;margin-top:6px}
ol{list-style:none;padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:16px 0}
li{background:#e6f3ed;padding:14px;border-radius:10px}li b{display:block;font-size:20px}li.dim{background:#eff1f0;color:#516967}li.stop{background:#fff0de;color:#814618}
details{padding:14px 20px;background:#fff;border:1px solid #ccd8d5;border-radius:12px;margin:12px 0}summary{cursor:pointer;font-weight:bold}
dl{display:grid;grid-template-columns:1fr 1.8fr;font-size:15px;margin:10px 0}dt,dd{padding:7px 0;border-top:1px solid #e4eae8}dd{margin:0}
footer{margin-top:18px}.device{display:flex;gap:10px;align-items:center;margin-bottom:10px}.device b{font-size:20px}
@media(max-width:620px){main{padding:20px 14px}nav{grid-template-columns:1fr 1fr;margin-top:16px}article,aside,details{padding:15px}ol{grid-template-columns:1fr;gap:6px;margin:10px 0}li{padding:9px 13px;display:flex;align-items:center;justify-content:space-between}li b{font-size:17px}dd{padding-left:8px}}
</style><main><header><small>OMNIS　/　10-2-2-18　·　시험 보드</small>
<h1>온도 0도와 측정값 없음은 어떻게 다를까?</h1>
<p>센서에 물어본 결과를 골라 보세요. 확인할 수 있었던 단계까지만 답이 남습니다.</p></header>"""
TAIL="""<footer>Windows x64에서 실행한 기록입니다. 일반 실행, 중간 코드, 시험 보드, 독립 모사기에서 같은 답을 확인했습니다. 실물 센서나 반도체를 연결하지 않았습니다.</footer></main>
<script>
const buttons=[...document.querySelectorAll('button')],panels=[...document.querySelectorAll('section')];
buttons.forEach((b,i)=>b.addEventListener('click',()=>{buttons.forEach((v,j)=>{v.setAttribute('aria-pressed',i===j);panels[j].hidden=i!==j})}))
</script></html>"""


def render():
    rows=read(BASE/"state-cases.json")["samples"]
    labels=["0도 측정","측정값 없음","확인 대기","연결 실패"]
    captions=["정상적으로 온도를 읽었습니다. 0도도 하나의 측정값입니다.",
        "조회를 끝냈고 등록된 측정값이 없다는 사실을 확인했습니다.",
        "조회 요청은 성공했습니다. 응답을 기다리고 있어 측정값이 있는지는 아직 모릅니다.",
        "연결이 끊겨 조회에 실패했습니다. 값의 존재 여부를 판단할 근거가 없습니다."]
    steps=["① 조회에 성공했나","② 확인을 마쳤나","③ 값이 있나"]
    nav="".join(f'<button aria-controls="s{i}" aria-pressed="{str(not i).lower()}">{label}</button>' for i,label in enumerate(labels))
    parts=[HEAD,"<nav>"+nav+"</nav>",'<div aria-live="polite">']
    for i,row in enumerate(rows[:4]):
        route=row["route"]
        marks=[]
        for j,q in enumerate(steps):
            c=route[j] if j<len(route) else 0
            cls="dim" if not c else "stop" if c%2==0 else ""
            label=CODES[c] if c else "판단 안 함"
            marks.append(f'<li class="{cls}"><small>{q}</small><b>{label}</b></li>')
        answer=escape(row["result"])
        style=" hidden" if i else ""
        parts.append(f"""<section id="s{i}"{style}><article>
        <div class="device"><small>안내 문구</small><b>{escape(rows[i+4]["result"])}</b></div>
        <p>{captions[i]}</p><ol>{''.join(marks)}</ol></article>
        <aside><small>옴니스 실행 결과　·　{row["entry"]}()</small><code>{answer}</code></aside>
        <article><small>보드에서 읽은 상태 표시　{row['flag']:03b}　·　기계어 {row["size"]:,}바이트</small></article></section>""")
    parts.append("""</div><details><summary>왜 세 자리로 보이나요?</summary>
    <p>이 예제의 상태 표시는 오른쪽부터 읽습니다. 첫 1은 조회 실패, 두 번째 1은 미확인, 세 번째 1은 값 없음을 뜻합니다. 1을 만나면 다음 단계는 판단하지 않습니다. 표시 000은 세 단계를 통과했다는 뜻이고 온도는 따로 보관됩니다.</p>
    <p>예를 들어 000은 온도가 0도든 12도든 같습니다. 실행기가 결과의 형식과 함께 해석합니다.</p></details>
    <details><summary>같은 규칙을 연락처 조회에 적용하면</summary><dl>""")
    for row in rows[8:]:
        parts.append(f'<dt>{row["entry"]}()</dt><dd>{escape(row["result"])}</dd>')
    parts.append("</dl></details>"+TAIL)
    return "".join(parts).encode()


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
            for i in range(4):
                tab.locator("button").nth(i).click()
                assert tab.locator("section:visible").count()==1
                assert tab.locator("section:visible code").inner_text()==SAMPLES[i][2]
                assert tab.locator("section:visible .device b").inner_text()==SAMPLES[i+4][2]
                assert tab.locator("section:visible li.dim").count()==[0,0,1,2][i]
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("button").nth(0).click()
            tab.screenshot(path=str(ROOT/"build"/f"states-{size}.png"))
            for d in tab.locator("summary").all():
                d.click()
            assert tab.locator("dd").all_text_contents()==[q[2] for q in SAMPLES[8:]]
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,examples=12,states=4,external=0,view=digest(VIEW))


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
