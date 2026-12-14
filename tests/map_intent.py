"""Offline drill-down into all the measured interactions."""
from trial_intent import *
TEMPLATE=ROOT/"tests/intent_map.html"
PAGE=OUT/"OMNIS_요청근거.html"

def render():
    _,cs=inspect_suite()
    entries=[]
    for c in cs:
        if c["question"]:
            expected=ui.QUESTIONS[c["question"]]
        else:
            x,y=c["axes"]
            rule=["한 번",x+" 기준",y+" 기준",x+" × "+y+" 기준"][c["index"]]
            expected=f'{c["roles"][c["side"]]} · {rule} · {c["amount"]} → {c["new"]}'
        entries.append(dict(request=c["request"],roles=c["roles"],group=c["group"],expected=expected))
    data=dict(models=MODELS,cases=entries,total=read(OUT/"trial.json"),rows=read(OUT/"audit.json")["rows"])
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()

def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];seen=set()
    trial=read(OUT/"trial.json");rows=read(OUT/"audit.json")["rows"]
    with sync_playwright()as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            page.set_viewport_size(dict(width=width,height=1040));page.goto(PAGE.as_uri())
            assert not errors,errors
            page.screenshot(path=ROOT/"tmp"/f"intent-{width}.png")
            for g,count in GROUPS.items():
                page.select_option("#group",g)
                for m in ("pool",*MODELS):
                    page.select_option("#model",m)
                    assert page.locator("details").count()==count
                    for j,a in enumerate((*ARMS,"direct")):
                        s=trial["direct"][g]if a=="direct"else trial["summary"][g][m][a]
                        text=page.locator("article").nth(j).text_content()
                        assert f'{s["success"]} / {s["tasks"]}'in text
                        if not s["success"]:assert "산출 불가"in text
                        else:assert f'{s["perSuccess"]["tokens"]:.2f}'in text
                    page.locator("summary").first.click()
                    page.locator("details").evaluate_all("(ds)=>ds.forEach(d=>d.open=true)")
                    matches=page.locator("tr").evaluate_all("(rows)=>Object.fromEntries(rows.map(r=>[r.dataset.id,r.textContent]))")
                    assert len(matches)==count*(5 if m=="pool"else 3)
                    for r in rows:
                        if r["group"]!=g or m!="pool"and r["model"]not in (m,"none"):continue
                        key=f'{r["index"]}/{r["arm"]}/{r["model"]}'
                        assert str(r["tokens"])+"토큰"in matches[key]
                        if r["decision"]:assert r["decision"]in matches[key]
                        seen.add(key)
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert len(seen)==90 and not errors and all(url.startswith("file:")for url in urls)
    return dict(page=digest(PAGE),episodes=len(seen),widths=[360,1080],external=0)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:PAGE.write_bytes(render());print("PASS",digest(PAGE))
    else:
        result=screen();save("screen-"+digest(PAGE)[:10],result);print("PASS",result)
