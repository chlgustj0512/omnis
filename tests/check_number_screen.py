from export_number_reader import collect, ROOT,PAGE,render,get,save,digest,json
from pathlib import Path
from playwright.sync_api import sync_playwright

def main():
    data=collect()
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
            tab.screenshot(path=str(ROOT/f"tmp/amount-{width}.png"),full_page=True)
            for c in data["choices"]:
                for name,key in [("kind","status"),("item","key"),("how","qty")]:
                    tab.locator("#"+name).select_option(value=c[key] or "")
                r=c["result"]
                assert tab.locator("#cmd").text_content()==c["command"]
                assert json.loads(tab.locator("#actual").text_content())==c["reply"]
                assert tab.locator("#answer").inner_text()==(r["total"] or "없음")
                assert tab.locator("#rows tr.mark td:first-child").all_text_contents()==[
                    row[0] for row in data["source"][1:] if not c["status"] or c["status"]==row[4]]
                assert tab.locator("#groups td").all_text_contents()==[str(t) for k,n,v in r["groups"] for t in [k,str(n)+"건",v]]
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                checks+=1
            tab.locator("#example details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("#second").click()
            tab.screenshot(path=str(ROOT/f"tmp/amount-scale-{width}.png"),full_page=True)
            assert "1,000,000" in tab.locator("#last").text_content()
            assert json.loads(tab.locator("#lastRaw").text_content())==data["last"]
            assert tab.locator("#stats tr").count()==6
            for t in ["20.34초","21.47초","10.82 MiB"]:
                assert t in tab.locator("#stats").inner_text(),tab.locator("#stats").inner_text()
            tab.locator("#scale details").evaluate("x=>x.open=true")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.locator("#first").click()
            assert tab.locator("#example").is_visible()
        browser.close()
    assert not errors and all(t.startswith("file:") for t in traffic),(errors,traffic)
    record=dict(widths=[375,1120],cases=checks,sha256=digest(PAGE),externalRequests=0)
    import sys
    if "--record" in sys.argv:save("screen",record)
    print(record)

if __name__=="__main__":main()
