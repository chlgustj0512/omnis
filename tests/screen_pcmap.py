"""Verify all four modes, counts, address disclosures, and offline loading."""
from playwright.sync_api import sync_playwright
from page_pcmap import VIEW,BASE,read,digest
from check_pcmap import ROOT,driver,DEST

def test():
    events=[]
    rows=read(BASE/"profiles.json")["examples"][:4]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda e:events.append(str(e)))
        tab.on("request",lambda req:events.append(req.url) if not req.url.startswith("file:") else None)
        tab.set_default_timeout(4000)
        for width in [360,1080]:
            tab.set_viewport_size(dict(width=width,height=940))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(DEST/f"report-{width}.png"))
            for i,item in enumerate(rows):
                tab.locator(f'label[for="m{i}"]').click()
                assert tab.locator("section:visible").count()==1
                panel=tab.locator(f"#s{i}")
                assert panel.is_visible()
                d=item["report"]
                assert panel.locator(".cards strong").all_text_contents()==[
                    f'{d["instructions"]:,}개',f'{d["bytes"]:,} B',d["value"]]
                expected={}
                for r in d["ranges"]:
                    if r["kind"]=="statement":
                        expected.setdefault(r["origin"]["line"],[]).append(r)
                panel.locator("summary").first.click()
                assert panel.locator("details[open]").count()==1
                shown=panel.evaluate("""e=>[...e.querySelectorAll("details")].map(d=>{
                    d.open=true;
                    return [d.querySelector("summary strong").textContent,d.querySelector("p").innerText]})""")
                assert len(shown)==len(expected)
                for (num,details),line in zip(shown,sorted(expected,key=lambda k:(-sum(x["instructions"] for x in expected[k]),k))):
                    assert num==f'{sum(x["instructions"] for x in expected[line]):,}개'
                    for s in expected[line]:
                        assert f'{s["start"]:,} 이상 {s["end"]:,} 미만' in details
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert not events
    return dict(widths=[360,1080],variants=len(rows),external=0,html=digest(VIEW))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    record=test()
    path=BASE/"screen.json"
    if not path.exists():
        driver.sealed(path,record)
    assert record==read(path)
    print(record)
