"""Show the results read from independently checked images."""
import sys
from html import escape
from build_frames import BASE,ROOT,digest,DEST
from check_frames import read,driver,ENTRIES

VIEW=BASE/"OMNIS_함수호출.html"
ARGS=[(0,0),(9,2),(-1,0),(1,2)]


def render():
    rows=read(BASE/"frames.json")["integration"][:4]
    answers=read(BASE/"kit.json")["answers"]
    cards=[]
    notes=["0은 유효한 결과입니다. 다음 함수도 이 값을 그대로 받습니다.",
           "두 번째 값을 먼저 썼어도 이름으로 자리를 찾으므로 9에서 2를 뺍니다.",
           "부호 없는 8비트는 0부터 255까지 담습니다. 첫째 값이 범위를 벗어나 계산 전에 실패합니다.",
           "입력은 둘 다 유효합니다. 뺄셈 결과가 음수여서 계산 단계에서 실패합니다."]
    for i,((name,want),r,(a,b),note) in enumerate(zip(ENTRIES.items(),rows,ARGS,notes,strict=True)):
        assert r["entry"]==name and r["result"]==want and answers[name]["raw"]==r["image"]
        cards.append(f"""<details {'open' if i==1 else ''}><summary>{i+1}　{a} − {b} <span>{escape(want)}</span></summary>
        <div class="path"><div>먼저 적은 값<br><b>second　{b}</b></div><div>나중에 적은 값<br><b>first　{a}</b></div></div>
        <p>첫째 {a}　−　둘째 {b}　→　<strong>{escape(want)}</strong></p>
        <p>{note}</p><small>실습판에서 실행하는 함수　{name}</small></details>""")
    return ("""<!doctype html><html lang="ko"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>옴니스 · 함수 사이의 값 전달</title>
    <style>*{box-sizing:border-box}body{background:#f5f3ec;color:#1c3340;margin:0;font:16px/1.7 'Malgun Gothic',sans-serif;word-break:keep-all}
    main{max-width:790px;margin:auto;padding:32px 16px}h1{font-size:clamp(24px,5vw,34px);line-height:1.35;margin:12px 0}
    summary{font-size:18px;font-weight:bold;cursor:pointer}span{float:right;color:#007362}details{padding:18px;border:1px solid #cfd8d4;border-radius:14px;margin:12px 0;background:white}
    small{color:#45596a}.path{display:flex;gap:12px;margin-top:18px}.path div{flex:1;background:#e7f2ed;padding:12px;border-radius:10px}
    @media(max-width:530px){span{float:none;display:block;padding-left:23px}.path{flex-direction:column;gap:5px}}
    </style><main><small>OMNIS　/　시험 보드　10-2-2-15</small>
    <h1>0을 돌려준 걸까,<br>계산이 실패한 걸까?</h1>
    <p>옴니스는 숫자와 성공 여부를 함께 넘깁니다. 두 수를 받아 빼고 그 결과를 다음 함수로 넘긴 네 가지 실행 기록입니다. 각 항목을 펼쳐 보세요.</p>"""
    +''.join(cards)+"""<small>일반 실행기, 시험 보드 모사기와 독립 모사기에서 결과를 대조했습니다.
    두 실패는 같은 범위 오류입니다. 실패 시점의 설명은 각 예제의 입력과 계산식에 근거합니다.</small></main></html>""").encode()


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
            tab.screenshot(path=str(DEST/f"frames-{width}.png"))
            assert tab.locator("summary").count()==4
            for i,(name,value) in enumerate(ENTRIES.items()):
                row=tab.locator("details").nth(i)
                if not row.get_attribute("open")=="":
                    row.locator("summary").click()
                assert row.locator("strong").inner_text()==value and name in row.locator("small").inner_text()
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        b.close()
    assert not errors,errors
    return dict(widths=[360,1080],examples=4,external=0,view=digest(VIEW))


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
