"""Show all routes and held-out requests, with the original generated responses."""
from trial_phrases import *
PAGE=OUT/"OMNIS_원문대조.html";TEMPLATE=ROOT/"tests/phrases_panel.html";STYLE=ROOT/"tests/intent_map.html"
def cards():
    turns={r["identity"]:r["reply"]["answer"] for r in lines(RESPONSES)}
    cs=read(SUITE)["cases"];ps=read(PROJECTS)["projects"]
    for r in lines(LOG):
        i=r["project"];c=ps[i]
        task=cs[i]["steps"][r["step"]-1]
        x,y=c["axes"]
        if r["group"]=="ask":
            goal=api.core.QUESTIONS[task["question"]]
        else:
            basis=["한 번",x+" 기준",y+" 기준",x+" × "+y][task["index"]]
            goal=f'{c["roles"][task["side"]]} · {basis} · {task["old"]} → {task["new"]}{c["unit"]}'
        entry={k:r.get(k) for k in ("group","route","inputTokens","outputTokens","ms","answered","status",
            "reason","complete","saved","scope","behavior","basis")}
        yield dict(entry,reply=turns.get(r["identity"]),q=task["request"],goal=goal,calls=len(r["calls"]))
def render():
    stats=read(OUT/"trial.json")
    payload=dict(stats=stats["summary"],routes=ROUTES,pairs=stats["pairs"],rows=list(cards()))
    css=STYLE.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",css).replace("__DATA__",wire(payload).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];seen=set()
    rows=list(cards());stats=read(OUT/"trial.json")["summary"]
    with sync_playwright()as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                    headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            page.set_viewport_size(dict(width=width,height=1150));page.goto(PAGE.as_uri())
            assert not errors,errors
            page.screenshot(path=ROOT/"tmp"/f"phrases-{width}.png")
            for g in GROUPS:
                page.select_option("#group",g)
                for m in (0,1):
                    page.select_option("#model",str(m))
                    for j,a in enumerate([*ROUTES[:2],*ROUTES[2+m*2:4+m*2]]):
                        page.locator("button").nth(j).click()
                        page.locator("summary").first.click()
                        items=page.locator("details").evaluate_all("(ds)=>ds.map(d=>{d.open=true;return d.textContent})")
                        for row,txt in zip([r for r in rows if r["group"]==g and r["route"]==a],items,strict=True):
                            assert row["q"] in txt
                            if row["reply"] is not None:assert row["reply"] in txt
                            seen.add((a,row["q"]))
                        for inc in (False,True):
                            page.locator("#setup").set_checked(inc)
                            stat=stats[g][a]
                            text=page.locator("tbody tr").nth(j).text_content()
                            assert f'{stat["asked"] if g=="ask" else stat["success"]} / {stat["tasks"]}' in text
                            if stat["success"]:
                                cost=stat["perSuccess"]["includingSetupMs" if inc else "ms"]/1000
                                assert f'{cost:.2f}초' in text,text
                            else:assert "산출 불가" in text
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert not errors and all(u.startswith("file:")for u in urls) and len(seen)==102
    return dict(page=digest(PAGE),episodes=len(seen),widths=[360,1080],external=0)
if __name__=="__main__":
    assert __debug__
    if "--build" in sys.argv:PAGE.write_bytes(render())
    else:
        r=screen();driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),r);print(r)
