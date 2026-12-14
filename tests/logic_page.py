"""An offline binary-only view over trace-circuit and trace-clock output."""
from pathlib import Path
import json
import re
import sys

from check_logic import OUT, BOARD, ROOT, read, digest, driver, previous

TEMPLATE = Path(__file__).with_name("logic_page.html")
PAGE = OUT / "OMNIS_회로추적.html"


def diagram(trace):
    rows = trace["lines"]
    known = {}
    for r in rows:
        form, text = r["form"], r["text"]
        if form in ("input", "state", "constant", "and", "or", "xor", "mux"):
            signal, rhs = re.fullmatch(r"wire (n\d+) = (.+);", text).groups()
            assert signal not in known
            r.update(signal=signal, refs=re.findall(r"\bn\d+", rhs))
            if form == "constant":
                r["constant"] = int(re.fullmatch(r"1'b([01])", rhs)[1])
            elif form in ("input", "state"):
                port, bit = re.fullmatch(r"((?:q|in)\d+)\[(\d+)\]", rhs).groups()
                r.update(port=port, bit=int(bit))
            elif form == "mux":
                assert rhs == "{} ? {} : {}".format(*r["refs"])
            else:
                assert rhs == ("{} " + {"and": "&", "or": "|", "xor": "^"}[form] + " {}").format(*r["refs"])
            assert all(pin in known for pin in r["refs"])
            known[signal] = r["line"]
        elif form in ("drive", "next"):
            r.update(refs=re.findall(r"\bn\d+", text))
            assert r["refs"] and all(pin in known for pin in r["refs"])
            r["target"] = int(re.search(r"\d+", text)[0])
    return dict(lines=rows, known=known, sha=trace["sha256"])


def render():
    charts = read(OUT/"traces.json")
    data = {kind: diagram(t) for kind, t in charts.items()}
    data["sources"] = [dict(file=file, lines=(previous.SOURCE/file).read_text("utf8").splitlines())
                       for file in (BOARD, "득점규칙.omni")]
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__LOGIC__", body).encode()


def check():
    from playwright.sync_api import sync_playwright
    assert render() == PAGE.read_bytes()
    events, urls = [], []
    table = read(OUT/"distribution.json")["transitions"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                     headless=True, chromium_sandbox=True)
        tab = browser.new_page(offline=True)
        tab.set_default_timeout(4000)
        tab.on("pageerror", lambda e: events.append(str(e)))
        tab.on("request", lambda req: urls.append(req.url))
        for width in (360, 1080):
            tab.set_viewport_size({"width": width, "height": 960})
            tab.goto(PAGE.as_uri())
            assert tab.evaluate("rows => rows.every(t=>solve('clock',t).next.join()==t.slice(5).join())", table)
            assert tab.evaluate("rows => rows.every(t=>solve('circuit',t).next[0]==t[5])", table)
            for key in ("clock", "circuit"):
                tab.locator("#" + key).click()
                assert tab.locator(".code").count() == (102 if key=="clock" else 71)
                assert tab.evaluate("""() => chart.lines.every(r=>{
                     select(r.line,false)
                     return document.querySelector('#shown').textContent===r.text &&
                        (!r.origin || document.querySelector('#source').textContent===
                         data.sources[r.origin.unit].lines[r.origin.line-1])
                })""")
                tab.locator("#go").click()
                assert tab.locator("#blue").input_value() == "1"
                tab.locator("#go").click()
                assert tab.locator("#blue").input_value() == "1"
                tab.locator("#start").click()
                tab.locator("#details .jump").first.click()
                assert tab.locator("#source").text_content()
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
                tab.locator("#start").click()
            tab.locator("#clock").click()
            tab.locator("#a").click()
            tab.locator("#b").click()
            tab.locator("#go").click()
            assert tab.locator("#yellow").input_value() == "1"
        browser.close()
    assert not events and all(url.startswith("file:") for url in urls), (events, urls)
    return dict(page=digest(PAGE), widths=[360, 1080], states=len(table), lines=173, external=0)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--write" in sys.argv:
        PAGE.write_bytes(render())
    if "--test" in sys.argv:
        result = check()
        driver.sealed(OUT / ("screen-"+digest(PAGE)[:10]+".json"), result)
        print(result)
