"""Build an offline explorer from verified raw answers, catalogues and independent totals."""
from package_menu import *
from trial_menu import BASE,LOG,SUITE,MODELS,ARMS,inspect_suite,report,libraries
TEMPLATE=ROOT/"tests/edit_menu_map.html"
CSS=ROOT/"tests/project_items_map.html"

def render():
    _,cases=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    trial=get("trial")
    assert trial==report(rows)
    refs=[];sources=[]
    for i,c in enumerate(cases):
        p=BASE/str(i)
        app=review.Review(p/"program.omni",p/"omnis.lock",libraries(p,len(c["names"])))
        sources.append(app.inputs[0].read_text("utf8"))
        view=app.list_rows()
        assert len(view)==len(c["names"])
        for r in rows:
            if r["index"]==i:
                for t in r["turns"]:
                    if t["event"]=="목록확인":assert t["result"]==view
        refs.append(list(app.refs.values()))
    data=dict(cases=cases,summary=trial["summary"],rows=rows,examples=get("controls")["examples"],
              steps=steps(),sources=sources,refs=refs,costs=get("costs")["groups"])
    style=CSS.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",style).replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda error:errors.append(str(error)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert not errors,errors
            for i,n in enumerate(["조회 또는 보류","조회 또는 보류","편집 가능","조회 또는 보류","대화 종료","대화 종료"]):
                p.locator("#example button").nth(i).click()
                assert p.locator("#number").text_content()==n
            p.locator("#example button").nth(2).click()
            seen=set()
            for group,results in get("trial")["summary"].items():
                p.locator(f'[data-k="{group}"]').click()
                for m in [*MODELS,"pool"]:
                    p.select_option("#model",m)
                    for j,k in enumerate(ARMS):
                        x=results[m][k]
                        assert p.locator(".metric").nth(j).text_content().startswith(f'{x["success"]} / {x["tasks"]}　')
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if m=="pool":continue
                    ok=0
                    for i,c in enumerate(read(SUITE)["cases"]):
                        if c["group"]!=group and not(c["group"]=="open"and c["size"]==group):continue
                        p.select_option("#task",str(i))
                        assert p.locator("#question").text_content()==c["request"]
                        assert p.locator("#answers article").count()==2
                        for k,article in enumerate(p.locator("#answers article").all()):
                            r,=[r for r in rows if r["model"]==m and r["index"]==i and r["arm"]==ARMS[k]]
                            assert article.locator("pre").count()==len(r["turns"])
                            if r["check"]["saved"]:assert "전체 합계　"+str(r["check"]["observed"][-1])in article.text_content()
                        ok+=p.locator("#answers .ok").count()
                        seen.add((m,i))
                    assert ok==sum(results[m][a]["success"]for a in ARMS)
            assert len(seen)==32
            p.locator("#twin").click()
            assert p.locator("#answers .ok").count()==1 and p.locator("#answers .bad").count()==1
            assert all("전체 합계　473"in a.text_content()for a in p.locator("#answers article").all())
            assert "통밀빵기부상자"in p.locator("#answers article").first.text_content()
            assert "쌀빵기부상자"in p.locator("#answers article").last.text_content()
            p.locator("#answers summary").last.click()
            assert p.locator("#answers pre").last.is_visible()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#answers summary").last.click()
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"menu-{width}.png"),full_page=True)
        app.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls),(errors,urls)
    return dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(PAGE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    raw=render()
    if not PAGE.exists():PAGE.write_bytes(raw)
    assert PAGE.read_bytes()==raw
    if "--check"in sys.argv:save("screen",screen())
    print("PASS",len(raw))
