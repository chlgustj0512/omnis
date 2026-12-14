import json
"""Paired review must work offline, with all labels and raw details on both widths."""
from export_restore import render,PATH,tools,digest,Path,read
from test_build_routes import ROOT,save
from playwright.sync_api import sync_playwright

def check():
    files=read("restore-files");assert PATH.read_bytes()==render(files).encode()
    rows=read("selection")
    seq=[(rows,a) for a in ("digits","marks")]
    downloads=0
    state=dict(edited="복구 성공",hold="보류 정답",wrong="오선택",missed="불필요한 보류",invalid="형식 오류")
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
            tab.locator("#direct").click()
            tab.screenshot(path=str(ROOT/f"tmp/restore-{width}.png"),full_page=True)
            inputs=tab.locator("input")
            for key,rec in files["programs"].items():
                for i in range(3):
                    inputs.nth(i).set_checked(str(i+1) in key.split("."))
                assert tab.locator("#price").inner_text()==f'{rec["price"]:,}원'
                assert rec["sha256"] in tab.locator("#evidence").text_content()
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                with tab.expect_download() as event:tab.locator("#save").click()
                download=event.value
                assert digest(download.path())==rec["sha256"]
                downloads+=1
            tab.locator("#none").click()
            assert tab.locator("#price").inner_text()=="6,500원"
            tab.locator("#all").click()
            assert tab.locator("#price").inner_text()=="4,000원"
            tab.locator("#compare").click()
            assert tab.locator("#q option").count()==12
            assert tab.locator("#title").inner_text()==rows["questions"][9][1]
            tab.screenshot(path=str(ROOT/f"tmp/undo-{width}.png"),full_page=True)
            for i in range(12):
                tab.locator("#q").select_option(index=i)
                assert tab.locator("#q").evaluate("q=>q.selectedIndex")==i
                assert tab.locator("#title").inner_text()==rows["questions"][i][1]
                for j in range(4):
                    tab.locator("#model").select_option(index=j)
                    tab.locator("details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    labels=tab.locator(".state").all_inner_texts()
                    raw=tab.locator("#trials pre").all_inner_texts()
                    assert len(raw)==len(labels)==2
                    for pos,(group,arm) in enumerate(seq):
                        model=("qwen2.5-coder:7b","llama3.1:8b")[j//2]
                        trial,=[x for x in group["trials"] if (x["model"],x["arm"],x["index"],x["seed"])==(model,arm,i,[17,29][j%2])]
                        assert labels[pos]==state[trial["outcome"]]
                        item=json.loads(raw[pos])
                        assert item["reply"]==trial["reply"] and item["candidate"]==trial["candidate"]
                    visits+=1
            tab.locator("#next").click();assert tab.locator("#title").inner_text()==rows["questions"][0][1]
            tab.locator("#prev").click();assert tab.locator("#title").inner_text()==rows["questions"][11][1]
            for name in rows["summary"]["digits"]:
                tab.locator("#scope").select_option(value=name)
                for enc in ("model","o200k_base","cl100k_base","qwen"):
                    tab.locator("#scale").select_option(value=enc)
                    for j,(group,arm) in enumerate(seq):
                        ref=group["summary"][arm][name]
                        want=ref["modelPerEdit"] if enc=="model" else ref["perEdit"][enc]
                        txt=tab.locator("#summary tr").nth(j).locator("td").last.inner_text()
                        assert (None if txt=="산정 불가" else float(txt.replace(",","")))==want
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors and traffic==[PATH.as_uri()]*3,(errors,traffic)
        result=dict(toolSha256=tools(),sha256=digest(PATH),visits=visits,widths=[375,1120],requests=0,downloads=downloads,browser=browser.version)
        browser.close()
        return result
if __name__=="__main__":
    result=check();save("restore-page",result);print(result)
