"""Validate the offline project and results explorer at two viewport widths."""
from run_goals import *
TEMPLATE=ROOT/"tests/goals_map.html"
PAGE=OUT/"OMNIS_목표검산.html"

def render():
    _,cs=inspect_suite()
    data=dict(models=MODELS,requests=[c["request"]for c in cs],
              rows=read(OUT/"audit.json")["rows"],stats=read(OUT/"trial.json")["summary"])
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()

def screen():
    from playwright.sync_api import sync_playwright
    seen=set();errors=[];urls=[]
    data=read(OUT/"trial.json")
    with sync_playwright()as pw:
        edge=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=edge.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda e:urls.append(e.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=990));p.goto(PAGE.as_uri())
            assert not errors,errors
            assert p.locator("#wanted").text_content()=="목표 144원"
            assert p.locator("#examples .ok").count()==3
            p.click("#second")
            assert p.locator("#wanted").text_content()=="목표 288원"
            assert p.locator("#examples .ok").count()==1
            p.screenshot(path=ROOT/"tmp"/f"goals-{width}.png")
            p.click("#zero")
            assert p.locator("#wanted").text_content()=="목표 46원"
            p.click("#first")
            for g,ms in data["summary"].items():
                p.select_option("#group",g)
                for m,arms in ms.items():
                    p.select_option("#model",m)
                    for j,a in enumerate(ARMS):
                        stat=arms[a]
                        assert p.locator("#stats b").nth(j).text_content()==f'{stat["success"]} / {stat["tasks"]}'
                    expected=[x for x in read(OUT/"audit.json")["rows"]if x["group"]==g and m in ("pool",x["model"])]
                    text=p.locator("#records").text_content()
                    for x in expected:
                        assert x["action"]in text and str(x["tokens"])+"토큰"in text
                        seen.add((x["index"],x["model"],x["arm"]))
                    p.locator("#records details").first.locator("summary").click()
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        edge.close()
    assert len(seen)==48 and not errors and all(url.startswith("file:")for url in urls)
    return dict(page=digest(PAGE),episodes=len(seen),widths=[360,1080],external=0)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:
        PAGE.write_bytes(render());print("PASS",digest(PAGE))
    else:
        result=screen();save("screen-"+digest(PAGE)[:10],result);print("PASS",result)
