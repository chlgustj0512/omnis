"""One offline, request-level view of the recorded paired trial."""
from html import escape
import sys
from trial_condition import OUT,ROOT,read,digest,seal,SUITE,ARMS,SEEDS

VIEW=OUT/"OMNIS_변경시점.html"
LABELS={"focus":"기존","split":"선행 검사"}
GROUPS={"open":"위치를 스스로 찾기","located":"사용자가 위치 지정","ask":"기다려야 하는 요청"}
ACTIONS={"list":"후보","source":"원문","edit":"편집","ask":"질문","stop":"종료"}
STYLE="""*{box-sizing:border-box}body{margin:0;color:#172b3a;background:#f4f5f1;font:16px/1.65 'Malgun Gothic',sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:985px;margin:auto;padding:28px 18px 60px}header{background:#153748;border-radius:19px;padding:23px;color:white}
small{font-size:13px}h1{font-size:clamp(23px,4vw,34px);letter-spacing:-1px;line-height:1.35;margin:15px 0}
header small{color:#a1e4ce;font-weight:bold}h2{font-size:21px;margin:30px 0 8px}p{margin:8px 0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:14px 0}
article,details{padding:16px;background:white;border-radius:12px;border:1px solid #ccd9d9}
strong{font-size:32px;color:#006651;display:block}article b,summary{font-weight:bold}
dl{font-weight:500;font-size:15px;margin:10px 0 0;display:grid;grid-template-columns:1fr auto}
dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}dt,dd{border-top:1px solid #e4eae8;padding:4px 0}
details{margin:8px 0;padding:12px 16px}summary{cursor:pointer}summary:focus-visible{outline:3px solid #1c8388}
aside{color:#435d68;font-size:14px}section{background:#f6f8f8;border-radius:10px;margin-top:12px;padding:12px}
.row{display:grid;grid-template-columns:1fr 1.2fr 2.8fr;gap:8px;border-top:1px solid #dce4e4;font-size:14px;padding:7px 0}
.ok{color:#006651}.miss{color:#9d361a}a{color:#185273}
@media(max-width:610px){.grid{grid-template-columns:1fr}main{padding:14px}header{padding:17px}.row{grid-template-columns:1fr 1fr}.row small{grid-column:span 2}}"""


def render():
    a=read(OUT/"accounting.json")
    cases=read(SUITE)["cases"]
    rows={(r["case"],r["arm"],r["seed"]):r for r in a["sessions"]}
    def result(r):
        if r["wrong"]:
            return "잘못 저장"
        if r["asked"]:
            return "선행 질문" if r["early"] else "질문 선택"
        return "정확히 완료" if r["ok"] else "미완료"
    def summary(g,arm):
        z=a["groups"][g][arm]
        def cost(k,d=1):
            x=z["perSuccess"]
            return f"{x[k]/d:,.2f}" if x else "산출 불가"
        action="질문" if g=="ask" else "완료"
        return f"""<article><b>{LABELS[arm]}</b><strong>{z['done']} / {z['count']}회</strong>
        {action}율 {z['rate']:.1%} · 잘못 저장 {z['wrong']}회
        <dl><dt>시도 전체 시간</dt><dd>{z['totals']['ms']/1000:.2f}초</dd>
        <dt>실패에 쓴 시간</dt><dd>{z['failed']['ms']/1000:.2f}초</dd>
        <dt>{action}당 입력 토큰</dt><dd>{cost('input')}</dd>
        <dt>{action}당 출력 토큰</dt><dd>{cost('output')}</dd>
        <dt>{action}당 도구 호출 수</dt><dd>{cost('tools')}</dd>
        <dt>{action}당 초</dt><dd>{cost('ms',1000)}</dd></dl></article>"""
    def attempt(r):
        s=r["stats"]
        actions=" → ".join(ACTIONS.get(act["tool"],act["tool"]) if act else "형식 오류" for act in r["actions"])
        return f"""<div class="row"><span>{LABELS[r['arm']]} · {SEEDS.index(r['seed'])+1}회차</span>
        <b class="{'ok' if r['ok'] else 'miss'}">{result(r)}</b>
        <small>{escape(actions or '모델 호출 전 종료')}<br>입력 {s['input']:,} · 출력 {s['output']:,} 토큰 · 도구 {s['tools']}회 · 재시도 {s['retries']}회 · 빌드 {s['builds']}회 · {s['ms']:,.1f} ms</small></div>"""
    def question(i):
        q=escape(cases[i-1]["steps"][0]["request"])
        return f'<section><b>{i:02d} · {"즉시 변경" if i<=16 else "확인 필요"}</b><p>{q}</p>'+''.join(
            attempt(rows[i,arm,seed]) for seed in SEEDS for arm in ARMS)+'</section>'
    def pair(i):
        typ=["일상 동작","이미 승인","다른 대상 보호","위치 지정"][(i-1)//4]
        q=read(SUITE)["common"][i-1]
        return f'<details><summary>{i:02d} · {typ}　{escape(q)}</summary>{question(i)}{question(i+16)}</details>'
    joint=[sum(r["both"] for r in a["joint"] if r["arm"]==arm and r["group"]=="open") for arm in ARMS]
    g=a["groups"]
    return (f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>옴니스 · 변경 시점과 편집 결과</title><style>{STYLE}</style><main>
    <header><small>OMNIS　/　AI 편집 실험　124</small>
    <h1>지금 바꿔 달라는 요청을<br>몇 번 정확히 끝냈을까?</h1>
    위치를 알려 주지 않은 12개 과제를 두 번씩 시도했습니다. 기존 방식은 {g['open']['focus']['done']}회, 조건을 먼저 검사하면 {g['open']['split']['done']}회 성공했습니다.</header>
    <h2>위치를 스스로 찾기</h2><p>정확한 변경 한 건의 비용에는 실패, 재시도, 탐색, 빌드와 검증이 모두 들어갑니다.</p>
    <div class="grid">{''.join(summary('open',arm) for arm in ARMS)}</div>
    <aside>로컬 모델의 실청구액은 확인할 수 없습니다. 토큰과 호출, 시간을 따로 셉니다. 한 과제의 두 회차는 서로 다른 과제 두 개로 보지 않습니다.</aside>
    <h2>같은 변경, 다른 조건</h2>
    <p>미지정 과제에서 지금 해야 할 변경과 기다려야 할 요청을 둘 다 맞힌 횟수는 기존 {joint[0]}/24회, 선행 검사 {joint[1]}/24회였습니다. 아래에서 짝을 펼쳐 볼 수 있습니다.</p>
    <aside>‘질문 선택’은 모델이 질문 동작을 골랐다는 뜻입니다. 문장 품질은 평가하지 않았습니다. ms는 1초의 천분의 1입니다.</aside>
    {''.join(pair(i) for i in range(1,17))}
    <h2>별도 집계 · 사용자가 위치 지정</h2><div class="grid">{''.join(summary('located',arm) for arm in ARMS)}</div>
    <h2>별도 집계 · 기다려야 하는 요청</h2>
    <p>위치 지정 여부와 관계없이 저장 없이 질문했을 때만 통과합니다. 변경 성공 수에는 더하지 않습니다.</p>
    <div class="grid">{''.join(summary('ask',arm) for arm in ARMS)}</div>
    <aside>🔴T3 [AI 생성] 합성 프로젝트 16개와 요청 32개 · 로컬 Qwen2.5 Coder 7B · 128회 관측 · <a href="accounting.json">집계 원문</a></aside>
    </main></html>""").encode()


def check():
    from playwright.sync_api import sync_playwright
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
            assert tab.locator("details").count()==16 and tab.locator(".row").count()==128
            tab.screenshot(path=str(ROOT/"build"/f"condition-{width}.png"))
            tab.locator("summary").first.click()
            assert tab.locator("details[open] .row").count()==8
            tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert all(c["steps"][0]["request"] in tab.locator("main").inner_text() for c in read(SUITE)["cases"])
        b.close()
    assert not errors,errors
    return dict(pairs=16,sessions=128,widths=[360,1080],external=0,view=digest(VIEW))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--screen" in sys.argv:
        data=check()
        path=OUT/"screen.json"
        if not path.exists():
            seal(path,data)
        assert read(path)==data
        print(data)
    else:
        data=render()
        if not VIEW.exists():
            VIEW.write_bytes(data)
        assert VIEW.read_bytes()==data
        print(digest(VIEW))
