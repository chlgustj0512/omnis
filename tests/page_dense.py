"""All comparisons in the offline page come from the local Windows measurements."""
from build_dense import BASE,ROOT,digest
from check_frames import read,driver
from memory_dense import check as measurements
import json,sys

VIEW=BASE/"OMNIS_큰목록.html"
WIDTHS=[360,1080]

def data():
    doc=measurements(read(BASE/"memory.json"))
    labels=["정수 5만 개","영문 1,024자","영문 65,536자","영문 524,288자","영문 982,856자"]
    return [dict(title=name,peak=[round(n/1048576,2) for n in r["peakWorking"]],
                 ms=[round(t,2) for t in r["ms"]],pairs=len(r["samples"][0]),
                 value=("있음(50000)" if r["key"]=="numbers" else str(r["n"])),
                 failure=r["key"]=="full") for name,r in zip(labels,doc["rows"],strict=True)]


def render():
    return ("""<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 큰 목록을 담는 방법</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f5f7;color:#112c40;font:16px/1.62 'Malgun Gothic',sans-serif;word-break:keep-all}
main{max-width:920px;padding:clamp(18px,4vw,40px) 16px;margin:auto}header{display:flex;justify-content:space-between;font-size:13px;font-weight:bold;border-bottom:1px solid #bfced8;padding-bottom:12px;color:#1e536d}
h1{font-size:clamp(26px,4.3vw,40px);line-height:1.3;margin:24px 0 12px;letter-spacing:-.05em}
p{color:#354e61;margin:.6em 0}nav{display:flex;flex-wrap:wrap;gap:6px;margin:24px 0 12px}button{font-weight:600;font-size:clamp(13px,1.86vw,15px);line-height:1.6;font-family:inherit;padding:10px 12px;border-radius:9px;border:1px solid #a6bbc8;color:#21425a;background:#fff;cursor:pointer}button[aria-pressed=true]{background:#123e57;color:#fff;border-color:#123e57}button:focus-visible{outline:3px solid #d66627;outline-offset:1px}
article{padding:clamp(16px,3vw,32px);background:white;border-radius:18px;border:1px solid #d6e0e8}
h2{font-size:clamp(19px,3vw,26px);margin:0;letter-spacing:-.04em}#meta,footer{font-size:13px;color:#53697a}
.row{display:flex;align-items:baseline;justify-content:space-between;gap:6px;flex-wrap:wrap;margin:18px 0 6px}
strong{font-size:22px;font-variant-numeric:tabular-nums}#new strong{color:#006556}
.track{height:14px;border-radius:5px;background:#f1f4f6;overflow:hidden}.bar{height:100%;background:#718897}.bar.green{background:#008673}
.note{font-size:14px;margin:4px 0}#info{background:#edf6f4;color:#144940;padding:12px 16px;border-radius:10px;margin:20px 0 0}
details{border-bottom:1px solid #c9d5df;padding:14px 0}summary{font-weight:bold;cursor:pointer}code{font-size:.95em;overflow-wrap:anywhere}footer{padding:16px 0}
</style>
<main><header><span>OMNIS　/　메모리 실험</span><span>10-2-2-20</span></header>
<h1>같은 일을 끝내는 데 쓴 메모리</h1>
<p>숫자 목록을 실행하거나 한 줄에 긴 글자를 넣어서 번역했습니다. 예제를 고르면 이전 판과 이번 판을 나란히 볼 수 있습니다.</p>
<nav aria-label="입력 선택"></nav>
<article aria-live="polite">
<h2></h2><p id="meta"></p>
<div class="row" id="old"><b>이전 판</b><strong></strong></div><div class="track"><div class="bar"></div></div><p class="note"></p>
<div class="row" id="new"><b>이번 판</b><strong></strong></div><div class="track"><div class="bar green"></div></div><p class="note"></p>
<p id="info"></p></article>
<details><summary>큰 수를 넣어도 괜찮을까?</summary>
<p>작은 정수만 모인 목록이 커질 때 정수 하나를 4바이트에 담습니다. 자리가 모자란 값이 들어오면 그 목록을 넓은 칸으로 옮깁니다. 원래 목록은 보존됩니다.</p>
<p>300개를 담은 같은 목록에서 두 갈래를 만들고 각각 수를 하나씩 추가한 뒤 301번째를 조회했습니다.</p>
<p>원래 목록　<code>없음</code><br>첫째　<code>있음(-2147483648)</code><br>둘째　<code>있음(123456789012345678901234567890)</code></p>
</details>
<details><summary>왜 영문 982,856자에서 멈출까?</summary>
<p>시험 보드에서 글자를 담는 구역은 982,864바이트이고 길이 정보가 8바이트입니다. 영문 b를 982,856개 넣으면 이 공간을 다 씁니다. 하나 더 넣으면 여덟 칸씩 자리를 잡는 규칙에 따라 총 982,872바이트가 필요해 번역을 거절합니다.</p>
</details>
<details><summary>무엇을 어떻게 쟀나?</summary>
<p>Windows가 기록한 각 실행 과정의 최대 물리 메모리 사용량을 비교했습니다. 1 MiB는 1,048,576바이트입니다. 프로그램 시작과 불러온 부품도 포함되므로 실행기 안의 128 MiB 할당 예산과 범위가 다릅니다.</p>
<p>두 판의 순서를 번갈아 바꿨습니다. 시간과 메모리는 각 항목의 중앙값이며 막대의 눈금은 선택한 사례의 큰 값에 맞춥니다. 같은 일을 마치지 못한 경우 속도나 절감률을 비교하지 않습니다.</p>
</details><footer>Windows x64 · 저장된 실측 결과 · 외부 통신 없음</footer></main>
<script>
const cases="""+json.dumps(data(),ensure_ascii=False)+""";
const nav=document.querySelector('nav');
function show(i){
 const r=cases[i];
 Array.from(nav.children).forEach((b,k)=>b.setAttribute('aria-pressed',k===i?'true':'false'));
 document.querySelector('h2').textContent=r.title+(i?' 번역':' 실행');
 document.querySelector('#meta').textContent='최대 물리 메모리 · 각 '+r.pairs+'회 측정의 중앙값';
 document.querySelectorAll('strong').forEach((el,k)=>{
  el.textContent=r.peak[k].toFixed(2)+' MiB';
  document.querySelectorAll('.bar')[k].style.width=(100*r.peak[k]/Math.max(...r.peak))+'%';
  const failed=r.failure&&k===0;
  document.querySelectorAll('.note')[k].textContent=(failed?'메모리 부족으로 중단':(i?'번역 완료':'실행 완료'))+' · '+r.ms[k].toFixed(2)+' ms';
 });
 document.querySelector('#info').textContent=r.failure?'이번 판은 글자를 끝까지 읽었고 보드가 982856을 돌려줬습니다. 이전 판은 도중에 멈춰 같은 작업의 속도를 비교할 수 없습니다.':i?'두 판이 만든 보드 파일이 바이트 단위로 일치했습니다.':'두 판 모두 마지막 값으로 있음(50000)을 돌려줬습니다.';
}
cases.forEach((r,i)=>{const b=document.createElement('button');b.textContent=r.title;b.onclick=()=>show(i);nav.append(b)});
show(3)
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
            for i,r in enumerate(data()):
                btn=tab.locator("button").nth(i)
                btn.click()
                assert btn.get_attribute("aria-pressed")=="true"
                assert tab.locator("h2").inner_text().startswith(r["title"])
                assert tab.locator("strong").all_text_contents()==[f"{v:.2f} MiB" for v in r["peak"]]
                assert ("중단" in tab.locator(".note").nth(0).inner_text())==r["failure"]
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("button").nth(3).click()
            tab.screenshot(path=str(ROOT/"build"/f"dense-{size}.png"))
            for d in tab.locator("summary").all():
                d.click()
            assert tab.locator("details[open]").count()==3
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,examples=5,external=0,view=digest(VIEW))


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
