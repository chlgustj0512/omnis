from export_row_stream import ROOT,PAGE,render,get,save,digest,json
from pathlib import Path
from playwright.sync_api import sync_playwright

def main():
    data=get("examples")
    assert PAGE.read_bytes()==render(data)
    errors=[];traffic=[];checks=0
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:traffic.append(req.url))
        tab.set_default_timeout(4000)
        for width in (375,1120):
            tab.set_viewport_size({"width":width,"height":900})
            tab.goto(PAGE.as_uri())
            tab.screenshot(path=str(ROOT/f"tmp/stream-{width}.png"),full_page=True)
            for c in data["cases"]:
                tab.locator("#kind").select_option(c["order"])
                tab.locator("#item").select_option(c["item"])
                tab.locator("#how").select_option(str(c["n"]))
                assert tab.locator("#cmd").text_content()==c["command"]
                assert json.loads(tab.locator("#actual").text_content())==c["raw"]
                values=[int(x) for x in tab.locator("#rows tr.mark td:first-child").all_text_contents()]
                assert values==(c["value"] if isinstance(c["value"],list) else [])
                assert ("보류" in tab.locator("#state").inner_text())==(c["raw"]["root"]["tag"]=="err")
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                checks+=1
            tab.locator("#example details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("#second").click()
            tab.screenshot(path=str(ROOT/f"tmp/stream-scale-{width}.png"),full_page=True)
            assert (f'{get("performance")["summary"]["1000000-count"]["high"]/1048576:.2f} MiB')==tab.locator("#memN").inner_text()
            assert "145.91 MiB"==tab.locator("#fileN").inner_text()
            assert "1,000,000" in tab.locator("#last").text_content()
            assert json.loads(tab.locator("#lastRaw").text_content())==get("performance")["late"]["output"]
            tab.locator("#scale details").evaluate("x=>x.open=true")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("#first").click()
            assert tab.locator("#example").is_visible()
        browser.close()
    assert not errors and all(t.startswith("file:") for t in traffic),(errors,traffic)
    record=dict(widths=[375,1120],cases=checks,sha256=digest(PAGE),externalRequests=0)
    save("screen",record);print(record)

if __name__=="__main__":main()
