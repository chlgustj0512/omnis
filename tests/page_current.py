"""An offline viewer of the patterns exercised by the width sweep, with verified examples."""
from html import escape
import sys
from build_current import ROOT,BASE,digest
from check_current import read,driver

VIEW=BASE/"OMNIS_같은비트.html"
WIDTHS=[360,1080]
HTML="""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 같은 비트를 다르게 읽기</title>
<style>
*{box-sizing:border-box}body{background:#f4f4ee;color:#1e353f;font:16px/1.65 'Malgun Gothic',sans-serif;margin:0;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:860px;margin:auto;padding:32px 18px 60px}h1{font-size:clamp(24px,4vw,34px);letter-spacing:-1px;line-height:1.35;margin:10px 0}h2{font-size:20px;margin:28px 0 8px}
small{color:#49646a;font-size:14px}p{margin:9px 0}section{background:#163647;color:#fff;padding:22px;border-radius:18px;margin:20px 0 12px}
.control{display:flex;align-items:center;flex-wrap:wrap;gap:10px}input{flex:1;min-width:90px;accent-color:#8fe0bd}label{font-weight:bold}
select{background:white;color:#173542;font:inherit;border:0;border-radius:6px;padding:4px 8px}
#pattern{font:bold clamp(21px,4vw,27px)/1.35 Consolas,monospace;letter-spacing:.13em;overflow-wrap:anywhere;display:block;margin:16px 0;color:#fbfbf6}
#pattern b{color:#ffbf7d}section p{font-size:14px;color:#cbe1e1}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}article,details{padding:16px;background:white;border-radius:14px;border:1px solid #cdd9d5}
article output{color:#086151;font:bold clamp(20px,3.5vw,29px)/1.5 Consolas,monospace;display:block}
aside{margin:15px 0;padding:14px;background:#ddeadf;border-radius:10px}aside.warn{background:#fce2c8;color:#75411a}
summary{cursor:pointer;font-weight:bold}.r{display:grid;grid-template-columns:1fr 2fr 2fr;gap:8px;font-size:14px;border-top:1px solid #d4e3df;padding:7px 0}
@media(max-width:630px){main{padding:18px 14px}.pair,.r{grid-template-columns:1fr}.r{gap:1px}section{padding:16px}input{min-width:115px}select{width:100%}}
</style></head><body><main>
<small>OMNIS　/　시험 보드　10-2-2-16</small>
<h1>같은 비트가 왜 −1도, 255도 될까?</h1>
<p>비트는 0이나 1을 담는 한 칸입니다. 칸 수와 읽는 방법을 바꿔 보세요.</p>
<section><div class="control"><label for="width">너비　<output id="w">8</output>비트</label>
<input id="width" type="range" min="1" max="64" value="8" step="1">
<select id="choice" aria-label="비트 모양"><option>모두 1</option><option>첫 칸만 1</option><option>첫 칸만 0</option><option>모두 0</option></select></div>
<output id="pattern"></output><p>주황색은 맨 왼쪽 칸입니다. 부호 있는 정수에서는 이 칸의 값이 음수입니다.</p></section>
<div class="pair" aria-live="polite"><article>부호 있는 정수<output id="signed"></output><small id="subtract"></small></article>
<article>부호 없는 정수<output id="unsigned"></output><small id="add"></small></article></div>
<aside id="board" aria-live="polite"></aside>
<small>위의 값은 브라우저에서 정수로 계산합니다. 같은 비트를 다시 읽는 동작과 숫자의 값 자체를 보존하는 변환은 다릅니다.</small>
<h2>옴니스에서 직접 실행한 예제</h2>
<details><summary>함수 8개의 실제 결과 펼치기</summary><p>오른쪽은 시험 보드용 기계어의 결과입니다. 범위 밖의 수는 조용히 잘라내지 않습니다.</p>
@EXAMPLES@</details>
<h2>이 실행기는 어떻게 만들었을까?</h2>
<p>원문에서 첫 실행기를 만들고, 그 실행기가 다음 판을 다시 조립했습니다. 두 판에서 확인한 파일 @COUNT@개가 모두 일치했습니다.</p>
<small>Windows x64 · PowerShell 7 · Zig @ZIG@ · 이전 옴니스 실행 파일 0개 · 실물 칩 성능은 측정하지 않았습니다.</small>
</main>
<script>
const node=id=>document.getElementById(id)
function show(){
 const n=Number(node('width').value), full=1n<<BigInt(n), top=full>>1n
 const raw=[full-1n,top,top-1n,0n][node('choice').selectedIndex]
 const first=raw>=top, left=raw%top, signed=first?raw-full:raw
 node('w').textContent=n
 const lead=document.createElement('b')
 lead.textContent=first?'1':'0'
 node('pattern').replaceChildren(lead,raw.toString(2).padStart(n,'0').slice(1))
 node('signed').textContent=signed
 node('unsigned').textContent=raw
 node('subtract').textContent=first?String(left)+' − '+String(top):'첫 칸이 0이라 나머지 칸의 값과 같습니다.'
 node('add').textContent=first?String(left)+' + '+String(top):'첫 칸이 0이라 나머지 칸의 값과 같습니다.'
 const over=raw>=(1n<<63n),board=node('board')
 board.className=over?'warn':''
 board.textContent=over?'일반 실행기는 이 값을 그대로 보존합니다. 시험 보드에서 이 무부호 값을 일반 정수로 넓히면 E_RV_RANGE 오류가 납니다.':'두 값 모두 시험 보드의 일반 정수 범위 안에 있습니다.'
}
node('width').addEventListener('input',show)
node('choice').addEventListener('change',show)
show()
</script></body></html>"""


def render():
    data=read(BASE/"conversions.json")
    samples=data["samples"]
    assert samples==read(BASE/"kit.json")["answers"]
    info=read(BASE/"clean.json")["reproduced"]
    cards="".join(f'<div class="r"><b>{escape(v["entry"])}</b><span>일반　{escape(v["ordinary"])}</span>'
                  f'<span>보드　{escape(v["board"])}</span></div>' for v in samples)
    return HTML.replace("@EXAMPLES@",cards).replace("@COUNT@",str(len(info["verified"]))).replace(
        "@ZIG@",escape(info["zig"])).encode()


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
            assert tab.locator("#signed").inner_text()=="-1" and tab.locator("#unsigned").inner_text()=="255"
            tab.screenshot(path=str(ROOT/"build"/f"current-{size}.png"))
            tab.locator("summary").click()
            assert tab.locator(".r").count()==8
            rows=tab.evaluate("""()=>{let results=[]
                for(let w=1;w<=64;w++)for(let i=0;i<4;i++){
                    node('width').value=w;node('choice').selectedIndex=i
                    node('width').dispatchEvent(new Event('input'))
                    results.push(['pattern','signed','unsigned'].map(x=>node(x).textContent)
                        .concat([node('board').className,document.documentElement.scrollWidth<=innerWidth]))
                }return results}""")
            for i,r in enumerate(rows):
                n=i//4+1
                top=1<<(n-1)
                x=(2*top-1,top,top-1,0)[i%4]
                assert r==[format(x,f"0{n}b"),str(x if x<top else x-2*top),str(x),
                           "warn" if x>=2**63 else "",True],(n,r)
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,examples=8,states=256,external=0,view=digest(VIEW))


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
