"""Build and exercise an offline viewer backed by the observed transition table."""
from check_board import ROOT, OUT, SOURCE, read, digest, driver, sys, json
TEMPLATE = ROOT / "tests/board_lab.html"
PAGE = OUT / "OMNIS_두버튼.html"


def render():
    evidence = read(OUT / "distribution.json")
    assert len(evidence["transitions"]) == 512
    assert read(OUT / "external.json")["compiler"] == evidence["binary"]
    data = dict(transitions=evidence["transitions"],
                sources={k:(SOURCE/k).read_text("utf8") for k in
                         ("두버튼.omni","득점규칙.omni","두버튼.clock","두버튼.wave","상태대조.omni")})
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__BOARD_DATA__", payload).encode()


def screen():
    from playwright.sync_api import sync_playwright
    events, urls = [], []
    assert PAGE.read_bytes() == render()
    table = read(OUT / "distribution.json")["transitions"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                     headless=True, chromium_sandbox=True)
        tab = browser.new_page(offline=True)
        tab.on("pageerror",lambda e: events.append(str(e)))
        tab.on("request",lambda req: urls.append(req.url))
        for width in (360,1080):
            tab.set_viewport_size({"width":width,"height":994})
            tab.goto(PAGE.as_uri())
            tab.set_default_timeout(4500)
            def scores():
                return [tab.locator("#"+k).text_content() for k in ("x","y")]
            assert scores() == ["0","0"] and tab.locator("#undo").is_disabled()
            tab.locator("#demo").click()
            assert scores() == ["1","1"]
            tab.evaluate("scrollTo(0,0)")
            tab.screenshot(path=ROOT/"tmp"/f"board-{width}.png")
            tab.locator("#undo").click()
            assert scores() == ["1","0"]
            tab.locator("#reset").click()
            for key, score in (("11","0"), ("10","0"), ("00","0"), ("10","1"), ("10","1")):
                tab.locator(f'button[data-key="{key}"]').click()
                assert scores()==[score,"0"]
            tab.locator("#inside summary").click()
            for file in SOURCE.iterdir():
                tab.select_option("#source",file.name)
                assert tab.locator("#code").text_content()==file.read_text("utf8")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            actual = tab.evaluate("""table=>table.map(row=>{
                historyRows=[{state:row.slice(0,3),key:'',reason:''}];
                advance(row.slice(3,5).join(''));render();
                return [+document.querySelector('#x').textContent,+document.querySelector('#y').textContent,
                        +document.querySelector('#lock').classList.contains('busy')];
            })""", table)
            assert actual == [row[5:] for row in table]
        browser.close()
    assert not events and all(url.startswith("file:") for url in urls), (events, urls)
    return dict(page=digest(PAGE), widths=[360,1080], transitions=512, external=0)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--build" in sys.argv:
        PAGE.write_bytes(render())
    else:
        record=screen()
        driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),record)
        print("PASS",record)
