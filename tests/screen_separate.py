"""Open the reports offline. Test every disclosure and width, including narrow devices."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from page_separate import VIEW
import trial_separate as t


def check():
    sessions=t.lines(t.LOG)
    cases=t.read(t.SUITE)["cases"]
    events=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda e:events.append(str(e)))
        tab.on("request",lambda req:events.append(req.url) if not req.url.startswith("file:") else None)
        tab.set_default_timeout(5000)
        for width in [360,1080]:
            tab.set_viewport_size(dict(width=width,height=920))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(t.ROOT/f"build/separate/separate-{width}.png"))
            for name in ("ask","located","open"):
                tab.locator(f'a[href="#{name}"]').click()
                assert tab.url.endswith("#"+name)
            assert tab.locator("summary").count()==len(cases)
            tab.locator("summary").first.click()
            assert tab.locator("details[open] article").count()==4
            expanded=tab.evaluate("""()=>[...document.querySelectorAll("details")].map(d=>{
                d.open=true;
                return [d.querySelector("summary").textContent,[...d.querySelectorAll("article")].map(a=>
                   a.querySelectorAll("li").length),document.documentElement.scrollWidth<=innerWidth]})""")
            for i,(query,steps,fits) in enumerate(expanded):
                assert cases[i]["steps"][0]["request"] in query
                assert fits and steps==[len(next(r for r in sessions if r["arm"]==a and r["seed"]==seed and r["project"]==i)["turns"]) for seed in t.SEEDS for a in t.ARMS]
            assert tab.locator("ol li").count()==len(t.lines(t.RESPONSES))
            tab.locator("summary").first.click()
            assert tab.locator("details[open]").count()==len(cases)-1
        browser.close()
    assert not events,events
    data=dict(widths=[360,1080],cases=len(cases),external=0,view=t.digest(VIEW),sessions=len(sessions))
    path=t.OUT/"screen.json"
    if not path.exists():
        t.seal(path,data)
    assert data==t.read(path)
    print(data)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    check()
