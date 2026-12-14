"""Offline navigation and narrow-screen checks for both reports."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from package_blocks import VIEW,BASE,ROOT,DEST,read,digest,driver
AI=ROOT/"output/grounding-0.23"
TASKS=AI/"OMNIS_사용처확인.html"


def check():
    cases=read(BASE/"graphs.json")["cases"]
    events=[]
    assert len(cases)==21
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda e:events.append(str(e)))
        tab.on("request",lambda req:events.append(req.url) if not req.url.startswith("file:") else None)
        tab.set_default_timeout(5000)
        for width in [360,1080]:
            tab.set_viewport_size(dict(width=width,height=900))
            tab.goto(TASKS.as_uri())
            assert tab.locator("summary").count()==18
            tab.locator("summary").first.click()
            assert tab.locator("details[open] article>div").count()==3
            assert tab.evaluate("""()=>[...document.querySelectorAll("details")].every(d=>{
                d.open=true;return document.documentElement.scrollWidth<=innerWidth})""")
            tab.evaluate("""()=>{document.querySelectorAll("details").forEach(d=>d.open=false);scrollTo(0,0)}""")
            tab.screenshot(path=str(DEST/f"requests-{width}.png"))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(DEST/f"helpers-{width}.png"),full_page=True)
            total=0
            for case in cases:
                tab.locator("#source").select_option(case["name"])
                tab.locator("#mode").select_option(case["mode"])
                g=case["graph"]
                assert str(g["kept"]) in tab.locator("#info").text_content()
                clicks=tab.evaluate("""()=>[...document.querySelectorAll('#labels button')].map(b=>{
                     b.click();return [b.className,b.getAttribute('aria-pressed'),
                     document.querySelector('#name').textContent,document.querySelector('#chain').textContent,
                     document.querySelector('#detail').textContent,document.documentElement.scrollWidth<=innerWidth]})""")
                for row,state in zip(g["rows"],clicks,strict=True):
                    cls,on,name,chain,detail,fits=state
                    assert fits and on=="true" and name==f'{row["number"]}번 · {row["label"]}'
                    assert cls==("root" if row["root"] else "linked" if row["parent"] else "off")
                    if row["parent"]:
                        path=[]
                        u=row
                        while True:
                            path.append(str(u["number"])+" "+u["label"])
                            if u["root"]:
                                break
                            u=g["rows"][u["parent"]-1]
                        assert chain==" → ".join(reversed(path))
                        assert str(row["start"]) in detail and str(row["end"]-row["start"])+"바이트" in detail
                    else:
                        assert "없습니다" in chain and str(row["bytesBefore"])+"바이트" in detail
                    total+=1
        browser.close()
    assert not events,events
    driver.sealed(AI/"screen.json",dict(view=digest(TASKS),cases=18,widths=[360,1080],external=0))
    report=dict(view=digest(VIEW),cases=len(cases),widths=[360,1080],clicksPerWidth=total,external=0)
    driver.sealed(BASE/"screen.json",report)
    print(report)

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    check()
