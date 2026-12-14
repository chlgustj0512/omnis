"""Paired review must work offline, with all labels and raw details on both widths."""
from export_slot_local import render,PATH,tools,digest,Path,read
from test_build_routes import ROOT,save
from playwright.sync_api import sync_playwright

def check():
    assert PATH.read_bytes()==render().encode()
    rows=read("local")
    errors=[];traffic=[];visits=0
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(viewport={"width":1120,"height":900},offline=True)
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.on("request",lambda r:traffic.append(r.url))
        tab.goto(PATH.as_uri())
        tab.set_default_timeout(5000)
        for width in (1120,375):
            tab.reload();tab.set_viewport_size({"width":width,"height":900})
            assert tab.locator("#q option").count()==48
            assert tab.locator(".state").all_inner_texts()==["수정 성공","승인 거절"]
            assert "같은 호출" in tab.locator("#pair").inner_text()
            tab.screenshot(path=str(ROOT/f"tmp/local-{width}.png"),full_page=True)
            for i in range(48):
                tab.locator("#q").select_option(index=i)
                assert tab.locator("#idx").inner_text()==f"{i+1} / 48"
                assert tab.locator("#title").inner_text()==rows["questions"][i//4][1]
                tab.locator("details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert all("검토표" in a for a in tab.locator("#pair pre").all_inner_texts())
                visits+=1
            tab.locator("#next").click();assert tab.locator("#idx").inner_text()=="1 / 48"
            tab.locator("#prev").click();assert tab.locator("#idx").inner_text()=="48 / 48"
            for name in rows["summary"]["standard"]:
                tab.locator("#scope").select_option(value=name)
                for enc in ("o200k_base","cl100k_base","qwen"):
                    tab.locator("#enc").select_option(value=enc)
                    for j,arm in enumerate(("standard","brief")):
                        ref=rows["summary"][arm][name]
                        assert float(tab.locator("#summary tr").nth(j).locator("td").last.inner_text().replace(",",""))==ref["perEdit"][enc]
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors and traffic==[PATH.as_uri()]*3,(errors,traffic)
        result=dict(toolSha256=tools(),sha256=digest(PATH),visits=visits,widths=[375,1120],requests=0,browser=browser.version)
        browser.close()
        return result
if __name__=="__main__":
    result=check();save("local-page",result);print(result)
