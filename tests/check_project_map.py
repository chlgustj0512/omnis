"""Offline paired comparison. Display the actual tool calls and both budgets."""
from package_project_items import PAGE,ROOT,get,read,digest,sys,steps,save,json
from trial_unseen import LOG,SUITE,wire,report,MODELS,ARMS
TEMPLATE=ROOT/"tests/project_items_map.html"
def render():
    rows=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    r=get("unseen")
    assert r==report(rows)
    programs=[(SUITE.parent/str(i)/"program.omni").read_text("utf8")for i in range(14)]
    data=dict(rows=rows,cases=read(SUITE)["cases"],steps=steps()[:8],summary=r["summary"],programs=programs)
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda error:errors.append(str(error)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert not errors,errors
            assert p.locator("#demo").text_content().endswith("2475")
            p.locator("#lab button").last.click()
            assert p.locator("#demo").text_content().endswith("2475")and p.locator("#verdict.bad").count()==1
            p.locator("#lab button").first.click()
            assert p.locator("#verdict.ok").count()==1
            n=0
            for group,results in get("unseen")["summary"].items():
                p.locator(f'[data-g="{group}"]').click()
                for m in [*MODELS,"pool"]:
                    p.select_option("#model",m)
                    for j,k in enumerate(ARMS):
                        x=results[m][k]
                        assert p.locator(".metric").nth(j).text_content().startswith(f'{x["success"]} / {x["tasks"]}　')
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if m=="pool":continue
                    ok=0
                    for i,c in enumerate(read(SUITE)["cases"]):
                        if c["group"]!=group:continue
                        p.select_option("#task",str(i))
                        assert p.locator("#question").text_content()==c["request"]
                        ok+=p.locator("#answers .ok").count()
                        n+=p.locator("#answers article").count()
                    assert ok==sum(results[m][a]["success"]for a in ARMS)
            assert n==56
            p.locator('[data-g="open"]').click()
            p.select_option("#who",MODELS[1])
            p.locator("#answers summary").last.click()
            assert p.locator("#answers pre").last.is_visible()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#answers summary").last.click()
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"project-items-{width}.png"),full_page=True)
        app.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls),(errors,urls)
    return dict(widths=[360,1080],episodes=n,tasks=14,externalRequests=0,page=digest(PAGE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    raw=render()
    if not PAGE.exists():PAGE.write_bytes(raw)
    assert PAGE.read_bytes()==raw
    if "--check"in sys.argv:save("screen",screen())
    print("PASS",len(raw))
