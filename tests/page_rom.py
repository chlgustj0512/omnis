"""Interactive, offline view of ten measured byte lookups on the test board."""
from build_rom import ROOT,BASE,digest
from strings_rom import driver,read,TEXT
import json,sys

VIEW=BASE/"OMNIS_글자읽기.html"
WIDTHS=[360,1080]


def render():
    record=read(BASE/"strings.json")
    positions=[r for r in record["probes"] if r["n"]==8 and -1<=r["pos"]<=8]
    assert [v["pos"] for v in positions]==list(range(-1,9))
    rows=[r["result"] for r in positions]
    assert rows==["없음"]+[f"있음({n})" for n in TEXT.encode()]+["없음"]
    data=[next(d for d in record["compare"] if d["key"]==k) for k in ["empty","mixed","ko","new","long"]]
    stats=""
    for d,name in zip(data,["빈 글자","A가🪐","가 × 256","가 × 600","가 × 8,192"],strict=True):
        def fmt(label):
            m=d[label]
            if "error" in m:
                return '<td colspan="2">이전 한도 초과</td>'
            return f'<td>{m["instructions"]:,}</td><td>{m["file"]:,}</td>'
        stats+=f'<tr><th>{name}</th>{fmt("before")}{fmt("after")}</tr>'
    return ("""<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 한글을 저장하면 몇 칸일까?</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f4ee;color:#182e32;font:16px/1.65 'Malgun Gothic',sans-serif;word-break:keep-all}
main{max-width:880px;padding:clamp(20px,5vw,56px) 16px;margin:auto}header{display:flex;justify-content:space-between;align-items:center;color:#176254;font-size:13px;font-weight:bold;border-bottom:1px solid #bfccc6;padding:0 0 14px}
h1{font-size:clamp(26px,5vw,43px);letter-spacing:-.055em;line-height:1.24;margin:.85em 0 .35em}p{margin:.6em 0;color:#365156}
article{background:white;padding:clamp(12px,3vw,28px);border:1px solid #d6dfd7;border-radius:18px;margin:24px 0}
.chars,#bar{display:grid;grid-template-columns:repeat(10,minmax(0,1fr));gap:clamp(2px,.7vw,8px)}
.chars span{text-align:center;border-radius:7px;margin-bottom:8px;padding:9px 0;background:#e3f1ef;color:#0b5247;font-size:22px;font-weight:700}
.chars span:nth-child(2){background:#ffebca;color:#81460e}.chars span:last-child{background:#e7ebf9;color:#404b84}
button{font:600 clamp(11px,2.2vw,17px)/1.6 Consolas,monospace;font-variant-numeric:tabular-nums;border:1px solid #b3c5bd;color:#243f43;background:#fff;padding:7px 0;border-radius:7px;cursor:pointer}
button small{display:block;font:inherit;font-size:12px;opacity:.78;margin-bottom:6px}button:first-child,button:last-child{border-style:dashed}
button[aria-pressed=true]{background:#075947;color:#fff;border-color:#075947}button:focus-visible{outline:3px solid #d95813;outline-offset:1px}
.legend{font-size:13px;color:#46605e;margin:0 0 16px}output{display:block;margin-top:20px;border-top:1px solid #d9e4df;padding-top:16px}code{font:600 clamp(13px,2.3vw,18px)/1.4 Consolas,monospace;overflow-wrap:anywhere}
strong{color:#065343}output strong{display:block;font-size:26px;margin:5px 0}#why{min-height:3.3em;margin-bottom:0}
details{margin:8px 0;border-top:1px solid #c3cfc9;padding:.65em .1em}summary{cursor:pointer;font-weight:700}table{border-collapse:collapse;width:100%;text-align:right;font-size:clamp(12px,2vw,16px);font-variant-numeric:tabular-nums;margin:12px 0}td,th{border-bottom:1px solid #d7dfd9;padding:.55em .18em}th:first-child{text-align:left}thead tr:first-child th{text-align:center}tbody td:nth-last-child(-n+2){color:#065343;font-weight:bold}td[colspan]{font-size:.9em}footer{color:#576969;font-size:13px;margin-top:20px}
</style><main><header><span>OMNIS　/　시험 보드</span><span>10-2-2-19</span></header>
<h1>세 글자가 여덟 칸을 씁니다</h1><p>UTF-8은 글자를 숫자로 저장하는 규칙입니다. 한 칸이 1바이트입니다. 아래에서 한 칸씩 눌러 보세요.</p>
<article><p class="legend">위 숫자는 0부터 센 위치이고 아래 숫자는 저장된 값입니다.</p>
<div class="chars"><span style="grid-column:2/3">A</span><span style="grid-column:3/6">가</span><span style="grid-column:6/10">🪐</span></div>
<div id="bar"></div><output aria-live="polite"><code></code><strong></strong><p id="why"></p></output></article>
<details><summary>같은 글자가 두 번 나오면 어떻게 저장할까?</summary>
<p>‘마지막’ 예제는 전체 길이를 구할 때와 마지막 칸을 읽을 때 같은 글자를 씁니다. 글자와 길이를 담는 데 16바이트가 듭니다. 두 곳이 같은 위치를 읽어 16바이트 한 벌만 담습니다.</p></details>
<details><summary>실행 명령과 파일 크기는 얼마나 달라졌을까?</summary>
<table><thead><tr><th></th><th colspan="2">이전</th><th colspan="2">이번</th></tr><tr><th>돌려준 글자</th><th>명령</th><th>바이트</th><th>명령</th><th>바이트</th></tr></thead><tbody>"""+stats+"""</tbody></table>
<p>같은 글자를 돌려주는 프로그램에서 시험 보드가 수행한 명령 수와 ELF 실행 파일의 전체 크기입니다. 빈 글자는 8바이트 늘었습니다. 명령 수로 실제 기기의 속도를 알 수는 없습니다.</p></details>
<footer>옴니스 실행기와 독립 모사기에서 대조한 결과입니다. 이 화면은 저장된 시험 결과를 보여 줍니다.</footer></main>
<script>
const rows="""+json.dumps(rows,ensure_ascii=False)+""",bar=document.querySelector('#bar');
function show(i) {
 for(const [k,b] of Array.from(bar.children).entries())b.setAttribute('aria-pressed',k===i?'true':'false');
 const p=i-1;
 document.querySelector('code').textContent='text.byte_at("A가🪐", '+p+')';
 document.querySelector('strong').textContent=rows[i];
 document.querySelector('#why').textContent=p<0?'0번이 시작입니다. 그 앞의 값을 읽지 않습니다.':p>7?'7번이 마지막입니다. 8번은 범위 밖이라 없음이 나옵니다.':p===0?'영문 A는 이 한 칸에 들어갑니다.':p<4?'‘가’를 담은 세 칸 중 '+p+'번째입니다. 세 칸이 모여야 ‘가’가 됩니다.':'고리 행성 기호를 담은 네 칸 중 '+(p-3)+'번째입니다.';
}
rows.forEach((v,i)=>{const b=document.createElement('button'),label=document.createElement('small');label.textContent=i-1;
 b.append(label,v==='없음'?'–':v.slice(3,-1));b.setAttribute('aria-label',(i-1)+'번 '+v);b.onclick=()=>show(i);bar.append(b)});
show(2);
</script></html>""").encode()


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
            want=['없음']+[f'있음({b})' for b in TEXT.encode()]+['없음']
            for i,v in enumerate(want):
                btn=tab.locator("button").nth(i)
                btn.click()
                assert tab.locator("strong").inner_text()==v
                assert btn.inner_text().split()[-1]==("–" if v=="없음" else v[3:-1])
                assert btn.get_attribute("aria-pressed")=="true"
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("button").nth(2).click()
            tab.screenshot(path=str(ROOT/"build"/f"rom-{size}.png"))
            for d in tab.locator("summary").all():
                d.click()
            assert tab.locator("tbody tr").count()==5
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,positions=10,external=0,view=digest(VIEW))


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
