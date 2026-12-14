"""Exercise every question, both model choices, both seeds and all token views."""
from export_restore_columns import ROOT,PAGE,data,render,json,save,digest
from playwright.sync_api import sync_playwright
from pathlib import Path

def check():
    d=data();assert PAGE.read_bytes()==render(d)
    errors=[]; traffic=[];pairs=0
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("request",lambda req:traffic.append(req.url))
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.set_default_timeout(4000)
        def fits():assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        for width in (375,1120):
            tab.set_viewport_size({"width":width,"height":960})
            tab.goto(PAGE.as_uri())
            tab.screenshot(path=str(ROOT/f"tmp/columns-{width}.png"),full_page=True)
            for p in d["pairs"]:
                for k,j in (("question","index"),("model","model"),("seed","seed")):
                    tab.locator("#"+k).select_option(str(p[j]))
                assert tab.locator("#ask").text_content()==p["question"]
                tab.locator("details").evaluate_all("nodes=>nodes.forEach(n=>n.open=true)")
                contents=tab.locator("pre").all_text_contents()
                for i,v in enumerate(p["views"]):
                    assert contents[i*2]==v["answer"] and json.loads(contents[i*2+1])==json.loads(v["content"])
                    assert ("bad" in tab.locator(".answer").nth(i).get_attribute("class"))==(v["outcome"] not in ("edited","hold"))
                fits();pairs+=1
            for key in ["both",*d["models"]]:
                tab.locator("#group").select_option(key)
                rows=tab.locator("#scores tr:first-child td").all_text_contents()
                assert [int(s.split()[0])for s in rows[1:]]==[summary[key]["edited"] for summary in d["summary"]]
                fits()
            tab.locator("#logBtn").click()
            tab.screenshot(path=str(ROOT/f"tmp/columns-cost-{width}.png"),full_page=True)
            for k,v in d["totals"].items():
                tab.locator("#enc").select_option(k)
                assert [f"{n:,}토큰" for n in v]==tab.locator("#bars b").all_text_contents()
                assert f"{100*(1-v[2]/v[1]):.2f}%" in tab.locator("#save").text_content()
                fits()
            tab.locator("#liveBtn").click()
            assert tab.locator("#live").is_visible()
        browser.close()
    assert not errors and all(t.startswith("file:")for t in traffic)
    return dict(widths=[375,1120],pairs=pairs,comparisonsPerWidth=48,sha256=digest(PAGE),externalRequests=0)
if __name__=="__main__":
    result=check();save("screen",result);print(result)
