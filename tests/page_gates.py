"""Offline, self-contained replay. The browser never runs a model or reads other files."""
import json
from pathlib import Path
import sys

from explain_gates import DEMO, SOURCE, CLOCK
from check_gates import ROOT, OUT, EXE, cli, read, driver, digest

TEMPLATE=Path(__file__).with_name("gates_page.html")
PAGE=OUT/"OMNIS_같은계산.html"


def render():
    demo=read(OUT/"explain.json")
    chart=json.loads(cli(DEMO,"trace-clock",SOURCE,CLOCK,exe=EXE))
    rows=[r["text"] for r in chart["lines"] if r["form"] in ("and","xor")]
    assert len(rows)==2 and chart["sha256"]==demo["reports"]["clock"]["sha256"]
    data=dict(reports=demo["reports"],truth=demo["truth"],source=(DEMO/SOURCE).read_text("utf8").split("\n\n")[0],lines=rows)
    payload=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__DATA__",payload).encode()


def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    table=read(OUT/"explain.json")["truth"]
    errors,urls=[],[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.set_default_timeout(3000)
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.on("request",lambda req:urls.append(req.url))
        for w in (360,1080):
            tab.set_viewport_size({"width":w,"height":940})
            tab.goto(PAGE.as_uri())
            assert not errors,errors
            assert tab.locator("#ng2").inner_text()=="연산 0개"
            assert tab.locator("#ng4").inner_text()=="연산 2개"
            tab.screenshot(path=str(ROOT/f"build/gates/screen-{w}.png"),full_page=True)
            for key,result in table.items():
                for field,val in zip(("a","b"),key,strict=True):
                    tab.locator("#"+field+" button",has_text=val).click()
                    assert tab.locator(f"#{field} [aria-pressed=true]").inner_text()==val
                assert tab.locator("#result").text_content()==result["four"]
                assert tab.locator("#mid").text_content()==result["shared"]
                assert tab.locator("#two").text_content()==("입력 범위 밖" if result["two"] is None else "결과　0")
                assert tab.locator("#four").text_content()=="결과　"+result["four"]
            for action,val in (("off","0"),("amb","X"),("clear","0")):
                tab.locator("#"+action).click()
                assert tab.locator("#result").text_content()==val
            tab.locator("summary").click()
            assert "1-5" in tab.locator("#source").inner_text()
            assert "n5 ^ n5" in tab.locator("#verilog").inner_text()
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert tab.evaluate("Array.from(document.querySelectorAll('pre')).every(p=>p.scrollWidth<=p.clientWidth)")
        browser.close()
    assert not errors and all(url.startswith("file:") for url in urls)
    return dict(page=digest(PAGE),widths=[360,1080],inputPairs=16,shortcuts=3,external=0)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if "--write" in sys.argv:
        PAGE.write_bytes(render())
    if "--test" in sys.argv:
        result=check()
        driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),result)
        print(result)
