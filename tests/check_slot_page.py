"""Read-only browser checks on the local, standalone review document."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from export_slot_intent import PATH,render
from test_build_routes import ROOT,digest,save,tools
import json
def check():
    assert PATH.read_bytes()==render().encode()
    raw=json.loads((PATH.parent/"intent.json").read_bytes())
    failures=[];traffic=[]
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(viewport={"width":1120,"height":840},offline=True)
        tab.set_default_timeout(5000)
        tab.on("pageerror",lambda e: failures.append(str(e)))
        tab.on("request",lambda r:traffic.append(r.url))
        tab.goto(PATH.as_uri())
        assert tab.locator("#cards .picked").inner_text().startswith("호출 2")
        tab.screenshot(path=str(ROOT/"tmp/slot-intent-desktop.png"),full_page=True)
        visits=0
        for width in (1120,375):
            tab.set_viewport_size({"width":width,"height":830})
            for idx,num in enumerate((48,26,3,9,6,4)):
                tab.locator("#filters button").nth(idx).click()
                assert tab.locator("#case option").count()==num
                if idx==0:
                    for i in range(num):
                        tab.locator("#case").select_option(index=i)
                        card=json.loads(tab.locator("#raw").text_content())
                        assert tab.locator(".call").count()==card["total"]
                        assert tab.locator(".picked,.bad").count()==int("site" in card)
                        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        visits+=1
                if width==375 and idx==5:
                    tab.evaluate("window.scrollTo(0,0)")
                    tab.screenshot(path=str(ROOT/"tmp/slot-intent-mobile.png"),full_page=True)
            tab.locator("#prev").click()
            assert tab.locator("#position").inner_text()=="4 / 4"
            tab.locator("#next").click()
            assert tab.locator("#position").inner_text()=="1 / 4"
            tab.locator("summary").click()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.locator("details").evaluate("(d)=>d.open=false")
        assert not failures and traffic==[PATH.as_uri()],(failures,traffic)
        assert visits==2*len(raw["trials"])
        info=dict(toolSha256=tools(),sha256=digest(PATH),browser=browser.version,visits=visits,widths=[375,1120],requests=0)
        browser.close()
        return info
if __name__=="__main__":
    info=check();save("page",info);print(info)
