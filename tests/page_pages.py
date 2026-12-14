"""All comparisons in the offline page come from the local Windows measurements."""
from build_pages import BASE,ROOT,digest
from check_frames import read,driver
from memory_pages import check as measurements
import json,sys

VIEW=BASE/"OMNIS_목록판본.html"
WIDTHS=[360,1080]

def data():
    doc=measurements(read(BASE/"memory.json"))
    labels=["추가만","1회 변경","256회 변경","800회 변경"]
    return [dict(title=name,peak=[round(n/1048576,2) for n in r["peakWorking"]],
                 ms=[round(t,2) for t in r["ms"]],pairs=len(r["samples"][0]),
                 saved=(r["count"] or 0)+1,failure=r["key"]=="한도")
            for name,r in zip(labels,doc["rows"],strict=True)]


def render():
    return ("""<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 목록 한 칸을 바꾸는 비용</title>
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
<main><header><span>OMNIS　/　메모리 실험</span><span>10-2-2-21</span></header>
<h1>한 칸을 고치면 얼마나 복사할까?</h1>
<p>정수 5만 개를 담고 마지막 값만 바꿉니다. 원본과 중간 판본을 모두 보관한 뒤 끝 값을 차례로 읽었습니다.</p>
<nav aria-label="입력 선택"></nav>
<article aria-live="polite">
<h2></h2><p id="meta"></p>
<div class="row" id="old"><b>이전 판</b><strong></strong></div><div class="track"><div class="bar"></div></div><p class="note"></p>
<div class="row" id="new"><b>이번 판</b><strong></strong></div><div class="track"><div class="bar green"></div></div><p class="note"></p>
<p id="info"></p></article>
<details><summary>64번째 값과 65번째 값의 차이는?</summary>
<p>책의 한 쪽에 64칸을 담았다고 생각해 보세요. 65번째 값을 고치면 둘째 쪽과 그쪽을 가리키는 목차가 새로 생깁니다. 다른 쪽은 원본과 공유합니다.</p>
<p>원본 65번째　<code>65</code><br>수정본 64번째　<code>64</code><br>수정본 65번째　<code>123456789012345678901234567890</code><br>수정본 66번째　<code>66</code></p>
</details>
<details><summary>정수 100만 개에서 실제로 확인한 범위</summary>
<p>내부 시험에서 65,537번째 값을 7로 바꾸고 두 목록을 전부 읽었습니다. 16,127개 묶음과 위치표를 공유하고 값 묶음 하나와 위치표 세 개를 새로 만들었습니다. 추가 할당량은 1,248바이트였습니다. 이 시험에서는 일반 프로그램의 실행 횟수 제한을 거치지 않았습니다.</p>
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
 document.querySelector('h2').textContent=r.title+' · '+r.saved+'개 판본';
 document.querySelector('#meta').textContent='최대 물리 메모리 · 각 '+r.pairs+'회 측정의 중앙값';
 document.querySelectorAll('strong').forEach((el,k)=>{
  el.textContent=r.peak[k].toFixed(2)+' MiB';
  document.querySelectorAll('.bar')[k].style.width=(100*r.peak[k]/Math.max(...r.peak))+'%';
  const failed=r.failure&&k===0;
  document.querySelectorAll('.note')[k].textContent=(failed?'메모리 부족으로 중단':'실행 완료')+' · '+r.ms[k].toFixed(2)+' ms';
 });
 document.querySelector('#info').textContent=r.failure?'이번 판은 원본과 수정본 800개의 끝 값을 모두 확인했습니다. 이전 판은 중단돼 속도 비교에서 제외합니다.':i?'원본은 50000, 마지막 판본은 '+(1-r.saved)+'입니다. 두 판 모두 중간 결과까지 일치했습니다.':'두 판 모두 마지막 값으로 있음(50000)을 돌려줬습니다.';
}
cases.forEach((r,i)=>{const b=document.createElement('button');b.textContent=r.title;b.onclick=()=>show(i);nav.append(b)});
show(2)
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
            tab.locator("button").nth(2).click()
            tab.screenshot(path=str(ROOT/"build"/f"pages-{size}.png"))
            for d in tab.locator("summary").all():
                d.click()
            assert tab.locator("details[open]").count()==3
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,examples=4,external=0,view=digest(VIEW))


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
