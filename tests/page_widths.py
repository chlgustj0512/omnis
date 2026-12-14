"""Show the three observed outcomes for a single operation and input pair."""
import json,sys
from build_widths import BASE,DEST,digest
from check_widths import driver,read

VIEW=BASE/"OMNIS_고정폭.html"
HTML="""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 255에 1을 더하면</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#183445;background:#eff4f6;font:16px/1.6 "Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main,header div{max-width:930px;margin:auto;padding:24px}header{background:#103249;color:white}
header small{color:#80edda}h1{font-size:clamp(22px,4vw,35px);line-height:1.3;margin:9px 0}
p{margin:5px 0}header p{color:#e4f0fe}label{font-size:14px;font-weight:bold}
.controls,.items{display:grid;gap:12px;grid-template-columns:repeat(4,1fr)}
select{display:block;margin-top:5px;border:1px solid #9fbacd;width:100%;padding:9px;border-radius:7px;font:inherit;color:#173747;background:white}
select:focus-visible,summary:focus-visible{outline:3px solid #bf6008;outline-offset:2px}
.items{grid-template-columns:repeat(3,1fr)}section,article,details{background:white;border:1px solid #d5e2ea;border-radius:13px;padding:17px}
section,details{margin:18px 0}article{border-top:4px solid #027668}
h2{margin:0 0 5px;font-size:17px}small,details p,footer{color:#486576}
output{display:block;font-size:clamp(20px,3vw,28px);line-height:1.4;font-weight:bold;color:#09605c;font-variant-numeric:tabular-nums}
#math{color:#12334e}article.bad{border-color:#b24a12}article.bad output{color:#a03809}
summary{cursor:pointer;font-weight:bold}footer,details{font-size:14px}
@media(max-width:690px){main,header div{padding:16px}.controls{grid-template-columns:1fr 1fr}.items{grid-template-columns:1fr}section,article{padding:12px}p{font-size:14px}section{margin:13px 0}}
</style>
<header><div><small>OMNIS　 /　 시험 보드　 /　 10-2-2-14</small>
<h1>숫자가 한 칸 넘치면?</h1><p>담을 수 있는 자릿수를 바꿔 보세요. 같은 계산을 세 가지 방식으로 처리한 결과입니다.</p></div></header>
<main><div class="controls">
<label>너비<select id="w"></select></label>
<label>정수 종류<select id="u"><option value="1">부호 없음</option><option value="0">부호 있음</option></select></label>
<label>연산<select id="op"><option value="+">더하기</option><option value="-">빼기</option><option value="*">곱하기</option></select></label>
<label>입력 예제<select id="ex"><option>최댓값과 단위</option><option>최솟값과 단위</option><option>최댓값 두 개</option><option>최솟값 두 개</option><option>최솟값과 최댓값</option><option>최댓값과 최솟값</option></select></label>
</div><section><small id="range"></small><output id="math"></output></section>
<div class="items">
<article><h2>기본 · 범위 검사</h2><output id="check"></output><p>담을 수 없으면 실패를 돌려줍니다. 실패와 숫자 0은 구분됩니다.</p></article>
<article><h2>포화 · 끝에서 멈춤</h2><output id="clip"></output><p>범위를 넘으면 가장 가까운 끝값을 씁니다.</p></article>
<article><h2>순환 · 아래만 남김</h2><output id="wrap"></output><p>정해 둔 비트 수만 남깁니다. 최댓값에 1을 더하면 최솟값으로 돌아옵니다.</p></article>
</div>
<details><summary>예제는 어떻게 확인했나요?</summary><p>옴니스가 생성한 기계어를 독립 모사기에서 실행했습니다. 위 계산식의 등호 오른쪽은 자릿수 제한 없이 별도로 구한 값입니다. 그 아래에는 세 방식으로 확인한 실제 결과가 나옵니다.</p>
<p>부호가 있는 1비트 정수는 -1과 0만 표현할 수 있어 단위로 -1을 썼습니다. 나머지는 1을 썼습니다. 같은 입력이 반복되는 예제도 있습니다.</p></details>
<footer>실물 칩의 측정값은 없습니다. 포화와 순환은 명시적으로 선택하는 방식입니다.</footer></main>
<script>
const rows=DATA;
const $=id=>document.getElementById(id);
for(let i=1;i<=64;i++)$('w').add(new Option(i+'비트',i));
$('w').value=8;
function draw(){
 const w=+$('w').value, u=+$('u').value, op=$('op').value, j=$('ex').selectedIndex;
 const [a,b,n,wrap,check,clip]=rows[[w,u,op,j].join('/')];
 const size=1n<<BigInt(w),lo=u?0n:-size/2n;
 $('range').textContent='범위　'+lo+' ~ '+(lo+size-1n);
 const signed=x=>x.startsWith('-')?'('+x+')':x;
 $('math').textContent=signed(a)+' '+(op==='*'?'×':op)+' '+signed(b)+' = '+n;
 $('check').textContent=check;
 $('check').parentElement.classList.toggle('bad',check==='E_RANGE');
 $('wrap').textContent=wrap;$('clip').textContent=clip;
}
for(const el of document.querySelectorAll('select'))el.addEventListener('change',draw);
draw();
</script></html>"""


def data():
    records={}
    for w,u,op,m,i,a,b,n,v in read(BASE/"widths.json")["examples"]:
        row=records.setdefault(f"{w}/{u}/{op}/{i}",[a,b,n,None,None,None])
        assert row[:3]==[a,b,n] and row[m+3] is None
        row[m+3]=v
    assert len(records)==2304 and all(None not in row for row in records.values())
    return records


def render():
    return HTML.replace("DATA",json.dumps(data(),separators=(",",":"))).encode()


def check():
    from playwright.sync_api import sync_playwright
    expected=data()
    errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                    headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
        for width in (360,1080):
            tab.set_viewport_size(dict(width=width,height=980))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(DEST/f"width-{width}.png"))
            assert tab.locator("#math").inner_text()=="255 + 1 = 256"
            tab.locator("summary").click()
            tab.select_option("#w",value="64")
            tab.select_option("#op",value="*")
            tab.select_option("#ex",index=2)
            assert tab.locator("#clip").inner_text()==str(2**64-1)
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            observed=tab.evaluate("""()=>{const result={}; for(const k in rows){
              const [w,u,op,i]=k.split('/');$('w').value=w;$('u').value=u;$('op').value=op;
              $('ex').selectedIndex=+i;draw();result[k]=['math','wrap','check','clip'].map(id=>$(id).textContent);
            }return result}""")
            assert set(observed)==set(expected)
            def fmt(x):
                return '('+x+')' if x.startswith('-') else x
            for k,(a,c,n,*values) in expected.items():
                sign=k.split("/")[2].replace("*","×")
                assert observed[k]==[f"{fmt(a)} {sign} {fmt(c)} = {n}",*values]
        b.close()
    assert not errors,errors
    return dict(widths=[360,1080],examples=len(expected),results=3*len(expected),external=0,view=digest(VIEW))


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
