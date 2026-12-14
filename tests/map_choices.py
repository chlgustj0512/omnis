"""Render the frozen data and test every result at both viewport sizes."""
from trial_choices import *
ROUTES=list(ARMS[:2])+[m+"/"+a for m in MODELS for a in ARMS[2:]]
PAGE=OUT/"OMNIS_후보대조.html"
TEMPLATE=ROOT/"tests/choices_panel.html"
STYLE=ROOT/"tests/intent_map.html"

def render():
    _,cs=inspect_suite()
    entries=[]
    for c in cs:
        if c["question"]:expected=adapter.core.QUESTIONS[c["question"]]
        else:
            x,y=c["axes"]
            rule=["한 번",x+" 기준",y+" 기준",x+" × "+y+" 기준"][c["index"]]
            expected=f'{c["roles"][c["side"]]} · {rule} · {c["amount"]} → {c["new"]}'
        entries.append(dict(request=c["request"],roles=c["roles"],expected=expected))
    payload=dict(routes=ROUTES,cases=entries,stats=read(OUT/"trial.json")["summary"],rows=read(OUT/"audit.json")["rows"])
    css=STYLE.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",css).replace("__DATA__",wire(payload).replace("<",r"\u003c")).encode()

def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];seen=set()
    stats=read(OUT/"trial.json")["summary"];rows=read(OUT/"audit.json")["rows"]
    with sync_playwright()as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            page.set_viewport_size(dict(width=width,height=1120));page.goto(PAGE.as_uri())
            assert not errors,errors
            page.screenshot(path=ROOT/"tmp"/f"choices-{width}.png")
            for j,n in enumerate((30,20,50)):
                page.locator("button").nth(j).click()
                assert page.locator("#expr").text_content().endswith("= "+str(n)+"원")
            page.uncheck("#allow");assert "보류"in page.locator("#out").text_content()
            assert page.locator("#expr").text_content().endswith("= 30원")
            for g,count in GROUPS.items():
                page.select_option("#group",g)
                for j,a in enumerate(ROUTES):
                    page.select_option("#route",a)
                    assert page.locator("details").count()==count
                    stat=stats[g][a]
                    text=page.locator("tbody .active").text_content()
                    assert f'{stat["success"]}/{count}'in text
                    if stat["success"]:assert f'{stat["perSuccess"]["tokens"]:.2f}'in text
                    else:assert "산출 불가"in text
                    page.locator("summary").first.click()
                    results=page.locator("details").evaluate_all("(ds)=>ds.map(d=>{d.open=true;return d.textContent})")
                    for r,txt in zip([r for r in rows if r["group"]==g and r["route"]==a],results,strict=True):
                        assert f'입력 {r["input"]}토큰'in txt and f'출력 {r["output"]}토큰'in txt
                        if r["answer"]:assert r["answer"]in txt
                        seen.add((r["index"],r["route"]))
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert len(seen)==len(rows)and not errors and all(s.startswith("file:")for s in urls)
    return dict(page=digest(PAGE),episodes=len(seen),widths=[360,1080],external=0)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:
        PAGE.write_bytes(render());print(digest(PAGE))
    else:
        result=screen();driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),result);print(result)
