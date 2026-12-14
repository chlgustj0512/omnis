"""Offline drill-down into observed register tests. No arithmetic re-simulation in JS."""
import sys,json
from check_arithmetic import read,BASE,DEST,digest,driver

VIEW=BASE/"OMNIS_정수연산.html"
HEAD="""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 시험 보드의 정수 연산</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#183644;background:#f2f6f7;font:16px/1.65 "Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main,header div{max-width:900px;margin:auto;padding:25px}header{background:#103149;color:white}
header small{color:#8ce7ce;letter-spacing:1px}h1{font-size:clamp(22px,4vw,32px);line-height:1.35;margin:10px 0}
header p{margin:0;color:#e4edf2}label{font-size:14px;font-weight:bold;display:block}
.controls{display:grid;grid-template-columns:1fr 1fr;gap:14px}
select{display:block;width:100%;min-width:0;background:white;border:1px solid #aac2ca;color:#15394b;
border-radius:9px;padding:10px;font:inherit;margin-top:4px}
select:focus-visible,summary:focus-visible{outline:3px solid #c9721d;outline-offset:2px}
#calc,details{background:white;padding:21px;border:1px solid #d2e1e7;border-radius:14px;margin:16px 0}
#calc{border-left:5px solid #007565}#calc.error{border-left-color:#be511d}
p{margin:8px 0 4px}small,footer,#why{color:#465f6d}#answer{display:block;color:#00645a;font-size:clamp(22px,4vw,32px)}
.error #answer{color:#a54012}#formula{font-size:clamp(16px,3vw,22px);font-variant-numeric:tabular-nums}
summary{cursor:pointer;font-weight:bold}ol{margin:10px 0;padding-left:24px}
li{padding:5px 2px}li::marker{font-weight:bold;color:#007565}
code{color:#234b60;background:#ecf2f4;padding:3px 6px;border-radius:5px;font:14px Consolas,monospace}
footer{font-size:14px}h2{font-size:20px;margin:20px 0 6px}
@media(max-width:550px){main,header div{padding:16px}body{font-size:14px}.controls{grid-template-columns:1fr;gap:8px}
#calc,details{padding:14px}h2{font-size:17px}}
</style>
<header><div><small>OMNIS　 /　 시험 보드　 /　 10-2-2-13</small>
<h1>정수를 더하다 범위를 벗어나면?</h1>
<p>옴니스로 만든 명령을 독립 모사기에서 실행했습니다. 같은 값으로 연산을 바꿔 보거나, 같은 비트가 부호에 따라 어떻게 달리 읽히는지 확인하세요.</p></div></header>
<main><div class="controls">
<label>연산<select id="op"></select></label><label>입력 예제<select id="sample"></select></label></div>
<section id="calc" aria-live="polite">
<small id="domain"></small><p id="formula"></p><strong id="answer"></strong><p id="why"></p>
</section>
<h2>선택한 연산의 시험 결과</h2><p id="checks"></p>
<details><summary>계산과 검사 순서 보기</summary><ol id="steps"></ol>
<small>조건을 통과하면 오류 표시와 멈춤 명령을 건너뜁니다. 아래는 파일에 있는 순서로, 한 번의 실행에서 모두 거치는 것은 아닙니다.</small>
<p id="raw"></p></details>
<footer>시험 보드의 기본 정수 계산은 부호 있는 64비트를 씁니다. 일반 옴니스 정수는 이 범위보다 큰 값도 지원합니다.
표시된 수는 검증된 사례에서 가져왔습니다. 실물 칩의 성능은 측정하지 않았습니다.</footer>
</main><script>
const rows="""
TAIL=""";
const $=k=>document.getElementById(k), op=$('op'), sample=$('sample');
const labels={'+':'덧셈','-':'뺄셈','*':'곱셈','%':'나머지','<':'작다','>':'크다','=':'같다','!=':'다르다','<=':'작거나 같다','>=':'크거나 같다'};
for(const r of rows)op.add(new Option(r.op+'　'+labels[r.op]+(r.unsigned?' · 부호 없음':''),op.options.length));
['최댓값과 1','최솟값과 −1','−1과 1','제곱하면 범위를 넘는 값','음수와 0','양수와 −1','음수끼리 같음','1과 2','0과 0','최솟값과 최댓값','제곱 경계 안쪽'].forEach((s,i)=>sample.add(new Option(s,i)));
const explanations={
 '+':['두 수를 더합니다.','왼쪽 값과 결과의 부호 차이를 구합니다.','오른쪽 값과 결과의 부호 차이를 구합니다.','양쪽 부호가 모두 달라졌는지 확인합니다.','범위를 지켰으면 계속합니다.'],
 '-':['왼쪽에서 오른쪽을 뺍니다.','왼쪽 값과 결과의 부호 차이를 구합니다.','두 입력의 부호 차이를 구합니다.','두 차이가 모두 생겼는지 확인합니다.','범위를 지켰으면 계속합니다.'],
 '*':['곱한 결과의 위쪽 64비트를 구합니다.','아래쪽 64비트를 구합니다.','아래쪽 부호를 위로 연장합니다.','연장한 부호가 위쪽 값과 같으면 계속합니다.'],
 '%':['오른쪽 값이 0이 아니면 계속합니다.','부호가 있는 나머지를 구합니다.'],
 '=':['두 입력의 서로 다른 비트를 찾습니다.','다른 비트가 없으면 참입니다.'],
 '!=':['두 입력의 서로 다른 비트를 찾습니다.','다른 비트가 하나라도 있으면 참입니다.'],
 '<':['왼쪽이 더 작은지 확인합니다.'],'>':['오른쪽이 더 작은지 확인합니다.'],
 '<=':['오른쪽이 더 작은지 확인합니다.','판정을 뒤집습니다.'],
 '>=':['왼쪽이 더 작은지 확인합니다.','판정을 뒤집습니다.']};
function show(){
 const r=rows[op.selectedIndex], c=r.checks, x=c.show[sample.selectedIndex], compare=!['+','-','*','%'].includes(r.op);
 const error=x.answer.startsWith('E_');
 $('domain').textContent=r.unsigned?'부호 없는 64비트 · 같은 비트에서 음수는 큰 양수로 읽힙니다.':'부호 있는 64비트';
 $('formula').textContent=x.a+'　'+r.op+'　'+x.b;
 $('answer').textContent=error?x.answer:compare?(x.answer==='1'?'참':'거짓'):x.answer;
 $('calc').classList.toggle('error',error);
 $('why').textContent=x.answer==='E_ZERO_DIVIDE'?'0으로 나눈 나머지를 계산하기 전에 멈췄습니다.':error?'64비트 정수로 정확히 담을 수 없어 멈췄습니다.':compare?'선택한 부호 규칙으로 비교한 결과입니다.':'보드의 표현 범위 안에서 정확히 계산했습니다.';
 const n=(c.counts.range||0)+(c.counts.divisionByZero||0);
 $('checks').textContent=c.cases+'건 중 결과 일치 '+(c.cases-n)+'건 · 예상한 오류 일치 '+n+'건';
 const list=$('steps'); list.replaceChildren();
 for(const note of explanations[r.op]){const li=document.createElement('li');li.textContent=note;list.append(li);}
 const raw=$('raw');raw.replaceChildren();
 for(const word of r.words){const code=document.createElement('code');code.textContent=word;raw.append(code,' ');}
}
op.onchange=sample.onchange=show;show();
</script></html>"""


def render():
    rows=read(BASE/"arithmetic.json")["rows"]
    data=json.dumps(rows,ensure_ascii=True,separators=(",",":")).replace("<","\\u003c")
    return (HEAD+data+TAIL).encode()


def check():
    from playwright.sync_api import sync_playwright
    rows=read(BASE/"arithmetic.json")["rows"]
    errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                             headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.set_default_timeout(5000)
        tab.on("pageerror",lambda x:errors.append(str(x)))
        tab.on("request",lambda x:errors.append(x.url) if not x.url.startswith("file:") else None)
        for width in [360,1080]:
            tab.set_viewport_size(dict(width=width,height=950))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(DEST/f"arith-{width}.png"))
            tab.locator("summary").click()
            tab.select_option("#op",value="3")
            tab.select_option("#sample",value="4")
            assert tab.locator("#answer").inner_text()=="E_ZERO_DIVIDE"
            values=tab.evaluate("""()=>{const o=document.querySelector('#op'),s=document.querySelector('#sample');
              let seen=[];for(const a of o.options){o.value=a.value;o.dispatchEvent(new Event('change'));
              for(const b of s.options){s.value=b.value;s.dispatchEvent(new Event('change'));
              seen.push([document.querySelector('#formula').textContent,document.querySelector('#answer').textContent,
              document.documentElement.scrollWidth<=innerWidth,[...document.querySelectorAll('code')].map(n=>n.textContent),
              document.querySelectorAll('#steps li').length]);}}return seen;}""")
            expected=[]
            for r in rows:
                compare=r["op"] not in ("+","-","*","%")
                for x in r["checks"]["show"]:
                    value=x["answer"]
                    expected.append([x["a"]+"　"+r["op"]+"　"+x["b"],["거짓","참"][int(value)] if compare else value,
                                     True,r["words"],len(r["plan"])//6])
            assert expected==values
        b.close()
    assert not errors,errors
    return dict(widths=[360,1080],operations=len(rows),examples=len(expected),external=0,view=digest(VIEW))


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
