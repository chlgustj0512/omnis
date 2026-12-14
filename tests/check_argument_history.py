import json
"""Paired review must work offline, with all labels and raw details on both widths."""
from export_argument_history import render,PATH,tools,digest,Path,read
from test_build_routes import ROOT,save
from playwright.sync_api import sync_playwright

def check():
    assert PATH.read_bytes()==render().encode()
    groups=[read("argument-model"),read("argument-model-clean")]
    seq=[(g,a) for g in groups for a in ("named","columns")]
    rows=groups[0]
    state=dict(edited="수정 성공",hold="보류 정답",wrong="잘못된 선택",missed="불필요한 보류",invalid="형식 오류")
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
            assert tab.locator("#q option").count()==12
            assert tab.locator("#title").inner_text()==rows["questions"][9][1]
            tab.screenshot(path=str(ROOT/f"tmp/args-{width}.png"),full_page=True)
            for i in range(12):
                tab.locator("#q").select_option(index=i)
                assert tab.locator("#idx").inner_text()==f"{i+1} / 12"
                assert tab.locator("#title").inner_text()==rows["questions"][i][1]
                for j in range(4):
                    tab.locator("#model").select_option(index=j)
                    tab.locator("details").evaluate_all("ds=>ds.forEach(d=>d.open=true)")
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    labels=tab.locator(".state").all_inner_texts()
                    raw=tab.locator("#trials pre").all_inner_texts()
                    assert len(raw)==len(labels)==4
                    for pos,(group,arm) in enumerate(seq):
                        model=("qwen2.5-coder:7b","llama3.1:8b")[j//2]
                        trial,=[x for x in group["trials"] if (x["model"],x["arm"],x["index"],x["seed"])==(model,arm,i,[17,29][j%2])]
                        assert labels[pos]==state[trial["outcome"]]
                        item=json.loads(raw[pos])
                        assert item["reply"]==trial["reply"] and item["candidate"]==trial["candidate"]
                    visits+=1
            tab.locator("#next").click();assert tab.locator("#idx").inner_text()=="1 / 12"
            tab.locator("#prev").click();assert tab.locator("#idx").inner_text()=="12 / 12"
            for name in rows["summary"]["named"]:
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
        result=dict(toolSha256=tools(),sha256=digest(PATH),visits=visits,widths=[375,1120],requests=0,browser=browser.version)
        browser.close()
        return result
if __name__=="__main__":
    result=check();save("argument-page",result);print(result)
