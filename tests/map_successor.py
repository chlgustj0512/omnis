"""Offline comparison. Test each visible question and result, including blocked tasks."""
from trial_successor import *
PAGE=OUT/"OMNIS_이어고치기.html"
STYLE=ROOT/"tests/intent_map.html"
TEMPLATE=ROOT/"tests/successor_panel.html"
def render():
    rows=[json.loads(x) for x in LOG.read_text("utf8").splitlines()]
    entries=[]
    for i,(case,c) in enumerate(zip(read(SUITE)["cases"],read(PROJECTS)["projects"],strict=True)):
        steps=[]
        for k,job in enumerate(case["steps"],1):
            if case["group"]=="ask":
                goal=api.core.QUESTIONS[job["question"]]
            else:
                x,y=c["axes"]
                role=c["roles"][job["side"]]
                basis=["한 번",x+" 기준",y+" 기준",x+" × "+y][job["index"]]
                goal=f'{role} · {basis} · {job["old"]} → {job["new"]}{c["unit"]}'
            step=dict(q=job["request"],goal=goal)
            for a in ARMS:
                r,=[r for r in rows if (r["project"],r["step"],r["arm"])==(i,k,a)]
                show={z:r.get(z) for z in ("complete","saved","answered","status","reason","session","ms")}
                if r["complete"]:
                    change,=r["review"]["plan"]["changes"]
                    show["detail"]=f'근거 “{r["evidence"][1][0]}” · {change["alias"]}의 {change["function"]} · 두 사용처 14개 결과와 변경 범위 일치'
                step[a]=dict(show,count=len(r["calls"]))
            steps.append(step)
        entries.append(dict(name=" · ".join(c["roles"])+"  ("+c["unit"]+")",group=case["group"],steps=steps))
    css=STYLE.read_text("utf8").split("<style>")[1].split("</style>")[0]
    payload=dict(stats=read(OUT/"trial.json")["summary"],cases=entries)
    return TEMPLATE.read_text("utf8").replace("__STYLE__",css).replace("__DATA__",wire(payload).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[]
    stats=read(OUT/"trial.json")["summary"]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            page.set_viewport_size(dict(width=width,height=1150));page.goto(PAGE.as_uri())
            assert not errors,errors
            page.screenshot(path=ROOT/"tmp"/f"successor-{width}.png")
            total=0
            for g in ("open","located","ask"):
                page.select_option("#group",g)
                page.locator("summary").first.click()
                assert page.locator("details").first.get_attribute("open") is not None
                texts=page.locator("details").evaluate_all("(ds)=>ds.map(d=>{d.open=true;return d.textContent})")
                cases=[c for c in read(SUITE)["cases"] if c["group"]==g]
                for c,txt in zip(cases,texts,strict=True):
                    for r in c["steps"]:assert r["request"] in txt
                total+=page.locator(".proof").count()
                for include in (False,True):
                    page.locator("#setup").set_checked(include)
                    for j,a in enumerate(ARMS):
                        s=stats[g][a]
                        msg=page.locator(".panel").nth(j).text_content()
                        assert f'{s["asked"] if g=="ask" else s["success"]} / {s["tasks"]}' in msg
                        key="includingSetupMs" if include else "ms"
                        if s["success"]:assert f'{s["perSuccess"][key]/1000:.2f}초' in msg
                        else:assert "산출 불가" in msg
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert total==40
        browser.close()
    assert not errors and all(s.startswith("file:") for s in urls)
    return dict(page=digest(PAGE),episodes=total,widths=[360,1080],external=0)
if __name__=="__main__":
    assert __debug__
    if "--build" in sys.argv:PAGE.write_bytes(render())
    else:
        result=screen()
        driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),result)
        print(result)
