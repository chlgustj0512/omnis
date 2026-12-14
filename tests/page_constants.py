"""An offline stepper over verified compiled examples. No browser-side compiler."""
import sys,json
from check_constants import read,BASE,digest,driver
from build_constants import DEST

VIEW=BASE/"OMNIS_상수명령.html"
HEAD="""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 정수 하나가 만들어지는 순서</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#15323f;background:#f0f5f5;font:16px/1.6 "Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main,header div{margin:auto;max-width:850px;padding:26px}header{background:#102f43;color:white}
header small{color:#8ce3d1;letter-spacing:1px}h1{font-size:clamp(22px,4vw,32px);line-height:1.35;margin:10px 0}
header p{color:#dcecf6;margin:0}label,th{font-weight:bold}
button,select{background:white;color:#163445;border:1px solid #bbd0d7;border-radius:8px;padding:9px 15px;font:inherit;cursor:pointer}
select{max-width:100%;font-variant-numeric:tabular-nums}label{margin-right:12px}
button:disabled{opacity:.55;cursor:default}button#next{background:#00645e;color:white;border-color:#00645e}
button:focus-visible,select:focus-visible{outline:3px solid #c66c00;outline-offset:2px}
section{background:white;border:1px solid #cddde0;margin:16px 0 12px;border-radius:16px;padding:22px}
small,#raw,footer{color:#416576}#status{display:flex;justify-content:space-between;font-size:14px;gap:10px}
progress{accent-color:#007162;width:100%;height:12px}strong{display:block;font-size:clamp(21px,5vw,36px);color:#00645e;margin:10px 0 0;line-height:1.2;font-variant-numeric:tabular-nums}
#raw{font:14px/1.5 Consolas,monospace;margin:12px 0}#action{font-weight:bold}
nav{display:flex;flex-wrap:wrap;gap:8px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:8px 9px;text-align:right;border-bottom:1px solid #d6e2e6}td:first-child,th:first-child{text-align:left}
tr[aria-current=true]{color:#08483f;background:#d2f1e8;font-weight:bold}code{font:15px Consolas,monospace}footer{font-size:14px;padding:12px 0}
@media(max-width:550px){main,header div{padding:17px}body{font-size:14px}section{padding:14px}td,th{padding:7px 3px}code{font-size:12px}td:nth-child(3){max-width:120px}select{display:block;width:100%;margin-top:4px}nav button{padding:8px 12px}}
</style>
<header><div><small>OMNIS　 /　 시험 보드　 /　 10-2-2-12</small>
<h1>정수 하나를 만들려면<br>명령이 몇 개 필요할까?</h1>
<p>0에서 출발합니다. 작은 수를 더하거나 이진수의 자리를 11칸 옮겨 2,048을 곱합니다. 실제로 빌드한 13개 예제에서 한 단계를 골라 보세요.</p></div></header>
<main><label for="sample">만들 정수</label><select id="sample"></select>
<section><div id="status"><span id="step"></span><span id="size"></span></div>
<progress value="0" max="1" aria-label="현재 단계"></progress>
<div aria-live="polite"><strong id="number"></strong><p id="action"></p></div><div id="raw"></div>
<nav><button id="reset">처음</button><button id="prev">이전</button><button id="next">다음</button><button id="last">끝</button></nav></section>
<table><thead><tr><th>순서</th><th>계산</th><th>계산 결과</th><th>기계어</th></tr></thead><tbody></tbody></table>
<footer>여기 표시된 바이트 수는 선택한 수를 만드는 명령에만 해당합니다. 기계어는 각 4바이트를 16진수로 표시했습니다. 보드 모사기와 독립 모사기로 대조한 기록을 펼쳐 봅니다. 실물 칩의 처리 시간은 측정하지 않았습니다.</footer></main>
<script>
const examples="""
TAIL=""";
const get=id=>document.getElementById(id), menu=get("sample");
const fmt=n=>n.toLocaleString('ko-KR');
const pretty=v=>fmt(BigInt(v));
for(const x of examples)menu.add(new Option(pretty(x.value),x.value));
let at=0;
function draw(n) {
 const eg=examples[menu.selectedIndex], count=eg.words.length;
 at=Math.min(count,Math.max(n,0));
 let v=0n;
 const table=document.querySelector("tbody");table.replaceChildren();
 get("number").textContent="0"; get("action").textContent="첫 명령을 실행하기 전입니다.";
 get("raw").textContent="0b0";
 for(let i=0;i<count;i++){
  const old=v,op=eg.plan[2*i],operand=BigInt(eg.plan[2*i+1]);
  v=op===1?v<<operand:v+operand;
  const calc=op===1?"× 2,048":"+ "+fmt(operand);
  const tr=table.insertRow();tr.setAttribute('aria-current',String(at===i+1));
  for(const text of [i+1,calc,fmt(v)])tr.insertCell().textContent=text;
  const code=document.createElement('code');code.textContent=eg.words[i];tr.insertCell().append(code);
  if(i+1===at){
   get("number").textContent=fmt(v);
   get("action").textContent=fmt(old)+" "+calc+(at===count?"　완성":"");
   get("raw").textContent="0b"+v.toString(2);
  }
 }
 if(String(v)!==eg.value)throw new Error("E_PLAN");
 get("step").textContent=at+" / "+count+" 단계";
 get("size").textContent="총 "+count+"개 · "+(4*count)+"바이트";
 const bar=document.querySelector('progress');bar.max=count;bar.value=at;
 get("prev").disabled=get("reset").disabled=at===0;
 get("next").disabled=get("last").disabled=at===count;
}
menu.value="4194305";menu.onchange=()=>draw(1);
get("prev").onclick=()=>draw(at-1);get("next").onclick=()=>draw(at+1);
get("last").onclick=()=>draw(Infinity);get("reset").onclick=()=>draw(0);
draw(2);
</script></html>"""


def render():
    examples=read(BASE/"constants.json")["examples"]
    return (HEAD+json.dumps(examples,ensure_ascii=True,separators=(",",":"))+TAIL).encode()


def check():
    from playwright.sync_api import sync_playwright
    examples=read(BASE/"constants.json")["examples"]
    errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                             headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.set_default_timeout(5000)
        tab.on("pageerror",lambda x:errors.append(x))
        tab.on("request",lambda x:errors.append(x.url) if not x.url.startswith("file:") else None)
        for width in [360,1080]:
            tab.set_viewport_size(dict(width=width,height=910))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(DEST/f"steps-{width}.png"))
            assert tab.locator("#number").inner_text()=="2,048"
            tab.locator("#prev").click()
            assert tab.locator("#number").inner_text()=="1"
            tab.locator("#next").click()
            tab.locator("#last").click()
            assert tab.locator("#number").inner_text()=="4,194,305"
            for e in examples:
                tab.select_option("#sample",value=e["value"])
                tab.locator("#reset").click()
                assert tab.locator("#number").inner_text()=="0" and tab.locator("#prev").is_disabled()
                result=tab.evaluate("""()=>{let out=[];while(!document.getElementById('next').disabled&&out.length<15){
                    document.getElementById('next').click();out.push([document.getElementById('number').textContent,
                    document.querySelector("tr[aria-current=true] code").textContent,document.documentElement.scrollWidth<=innerWidth]);}
                    return out}""")
                total=0
                for j,(n,word,fits) in enumerate(result):
                    total=total*2048 if e["plan"][2*j] else total+e["plan"][2*j+1]
                    assert n==format(total,",") and word==e["words"][j] and fits
                assert len(result)==len(e["words"]) and total==int(e["value"])
        b.close()
    assert not errors,errors
    return dict(widths=[360,1080],examples=len(examples),steps=sum(len(e["words"]) for e in examples),
                external=0,view=digest(VIEW))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--screen" in sys.argv:
        data=check()
        path=BASE/"screen.json"
        if not path.exists():
            driver.sealed(path,data)
        assert read(path)==data
        print(data)
    else:
        data=render()
        if not VIEW.exists():
            VIEW.write_bytes(data)
        assert VIEW.read_bytes()==data
        print(digest(VIEW))
