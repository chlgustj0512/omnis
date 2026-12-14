"""All six paths and all 144 trial cards at phone and desktop widths, offline."""
from export_restore_query import PAGE, get, build, render, ROOT, digest, record
from pathlib import Path
from playwright.sync_api import sync_playwright
def check():
    data=build()
    assert PAGE.read_bytes()==render(data)
    states=dict(edited="복구 성공",hold="보류 정답",wrong="오선택",missed="불필요한 보류",invalid="형식 오류")
    traffic=[];errors=[];seen=downloads=checked=0
    def fits():assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(viewport={"width":1120,"height":940},offline=True)
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.on("request",lambda r:traffic.append(r.url))
        tab.set_default_timeout(4000)
        for width in [1120,375]:
            tab.set_viewport_size({"width":width,"height":920})
            tab.goto(PAGE.as_uri())
            tab.screenshot(path=str(ROOT/f"tmp/query-{width}.png"),full_page=True)
            tab.locator("#demo details").evaluate("x=>x.open=true")
            for pos in ["왼쪽","오른쪽"]:
                tab.locator("#side button",has_text=pos).click()
                for f in ["수량","포장","상품"]:
                    tab.locator("#field button",has_text=f).click()
                    check=data["samples"][pos+f];rec=check["example"]
                    assert check["reply"] in tab.locator("#proof").inner_text()
                    assert tab.locator("#command").inner_text()=="./입력찾기.ps1 -입력 "+f+" -"+pos+" 1"
                    assert bool(check["number"])==tab.locator("#download").is_enabled()
                    if pos=="오른쪽":
                        assert tab.locator("#answer").inner_text()==f'오른쪽 {rec["price"]:,}원'
                        assert rec["item"] in tab.locator("#description").inner_text()
                        with tab.expect_download() as event:tab.locator("#download").click()
                        assert digest(event.value.path())==rec["sha256"]
                        downloads+=1
                    else:assert tab.locator("#answer").inner_text()=="저장 보류"
                    fits();checked+=1
            tab.locator("#study").click()
            tab.screenshot(path=str(ROOT/f"tmp/query-study-{width}.png"),full_page=True)
            for i in range(12):
                tab.locator("#task").select_option(index=i)
                assert tab.locator("#question").inner_text()==data["tasks"][i]["question"]
                for j,(model,seed) in enumerate(data["choices"]):
                    tab.locator("#model").select_option(index=j)
                    tab.locator("#compare details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
                    fits()
                    for k,a in enumerate(data["arms"]):
                        r,=[r for r in data["trials"] if r[:4]==[i,a,model,seed]]
                        card=tab.locator("#cases article").nth(k)
                        assert card.locator("pre").text_content()==r[5]
                        assert card.locator(".grade").inner_text()==states[r[4]]
                        seen+=1
            tab.locator("#try").click()
            assert tab.locator("#demo").is_visible()
        browser.close()
    assert not errors and not any(not url.startswith(("file:","blob:")) for url in traffic),(errors,traffic)
    return dict(sha256=digest(PAGE),cases=checked,downloads=downloads,views=seen,widths=[1120,375],requests=0)

if __name__=="__main__":
    value=check();record("screen",value);print(value)
