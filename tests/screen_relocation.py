"""Exercise the live navigation against captured instruction addresses."""
from pathlib import Path
from unittest.mock import patch
import tempfile
from package_relocation import VIEW, SCREEN, ROOT, BIN, DEST, BASE, digest, driver, read, parent
from playwright.sync_api import sync_playwright
import screen_encoding as old

AI=ROOT/"output/reach-0.23"
REPORT=AI/"OMNIS_함께쓰는계산.html"

def run():
    with patch.multiple(old,VIEW=VIEW,SCREEN=SCREEN,BIN=BIN,ROOT=DEST/"screen-work"),patch.object(parent,"DEST",DEST):
        for sub in ("tmp","build/encoding"):
            (old.ROOT/sub).mkdir(exist_ok=True,parents=True)
        old.run()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        with patch.object(parent,"DEST",DEST):
            data=parent.snapshot(Path(d),BIN,old.SAMPLE)
    observed=[data["rows"][s["i"]] for s in data["trace"]]
    all_moves=[i+1 for i,x in enumerate(observed) if "target" in x]
    reverse=[i+1 for i,x in enumerate(observed[:-1]) if x.get("target",x["pc"])<x["pc"]
             and x["target"]==observed[i+1]["pc"]]
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                  headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
        for width in [360,1080]:
            tab.set_viewport_size({"width":width,"height":880})
            tab.goto(VIEW.as_uri())
            for key,steps in [("transfer",all_moves),("reverse",reverse)]:
                tab.locator("#home").evaluate("(el)=>el.click()")
                clicks=tab.evaluate("""key=>{
                  const btn=document.getElementById(key),results=[];
                  while (!btn.disabled && results.length<500) {
                    btn.click();results.push([Number(document.getElementById('slider').value),
                      document.getElementById('destination').textContent,
                      document.documentElement.scrollWidth<=innerWidth])
                  }
                  return results;
                }""",key)
                assert [r[0] for r in clicks]==steps
                for n,text,fits in clicks:
                    item=observed[n-1]
                    assert fits and f"0x{item['target']:X}" in text and str(abs(item["fields"][5]))+"바이트" in text
                    if item["form"]=="B" and item["fields"][5]!=4:
                        assert ("조건이 맞아" in text)==(observed[n]["pc"]==item["target"])
            tab.screenshot(path=str(DEST/f"jumps-{width}.png"),full_page=True)
            tab.goto(REPORT.as_uri())
            assert tab.locator("details").count()==12
            tab.locator("summary").last.click()
            assert "잘못된 저장" in tab.locator("details[open]").text_content()
            assert tab.evaluate("""()=> [...document.querySelectorAll("details")].every(d=>{
                d.open=true;return document.documentElement.scrollWidth<=innerWidth
            })""")
            tab.locator("summary").last.click()
            tab.evaluate("""()=>{document.querySelectorAll("details").forEach(d=>d.open=false);scrollTo(0,0)}""")
            tab.screenshot(path=str(DEST/f"cases-{width}.png"))
        browser.close()
    assert not errors,errors
    data=dict(views=[digest(VIEW),digest(REPORT)],steps=426,transfers=len(all_moves),backward=len(reverse),
              widths=[360,1080],external=0)
    driver.sealed(BASE/"navigation.json",data)
    driver.sealed(AI/"screen.json",dict(view=digest(REPORT),cases=12,widths=data["widths"],external=0))
    print(data)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    run()
