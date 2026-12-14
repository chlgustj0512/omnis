"""Check every rendered step against an independent capture, with the browser offline."""
import tempfile
from pathlib import Path
from package_encoding import (VIEW,SCREEN,digest,driver,read,snapshot,BIN,ROOT,SAMPLE)
from playwright.sync_api import sync_playwright


def run():
    errors,urls=[],[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        trace=snapshot(Path(d),BIN,SAMPLE)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:urls.append(req.url))
        tab.set_default_timeout(4500)
        for width in [360,1080]:
            tab.set_viewport_size({"width":width,"height":925})
            tab.goto(VIEW.as_uri())
            assert tab.locator("#jump option").count()==8
            tab.locator("#next").click()
            assert tab.locator("#slider").input_value()=="2"
            tab.locator("#prev").click()
            assert tab.locator("#prev").is_disabled()
            tab.locator("#nextline").click()
            assert tab.locator("#source code.active").text_content()==trace["source"][9]
            for n,step in enumerate((33,104,175,256,337),1):
                tab.locator("#jump").select_option(index=n)
                assert int(tab.locator("#slider").input_value())==step
            tab.locator("#nextline").click()
            tab.screenshot(path=str(ROOT/f"build/encoding/view-{width}.png"),full_page=True)
            observed=tab.evaluate("""() => {
                const node = id => document.getElementById(id);
                const slider=node('slider'), frames=[];
                for(let i=1;i<=Number(slider.max);i++){
                    slider.value=i;
                    slider.dispatchEvent(new Event('input'));
                    frames.push([node('word').textContent,node('addr').textContent,
                      node('bits').textContent,node('effect').textContent,node('origin').textContent,
                      document.querySelector('#source code.active').textContent,
                      document.documentElement.scrollWidth<=innerWidth])
                }
                return frames;
            }""")
            assert len(observed)==len(trace["trace"])==426
            for n,(actual,frame) in enumerate(zip(observed,trace["trace"],strict=True)):
                r=trace["rows"][frame["i"]]
                x,y,bits,effect,origin,source,ok=actual
                assert x==r["word"].upper() and y==f'위치 0x{r["pc"]:X}'
                assert bits==format(int(x,16),"032b") and ok,(width,n,actual)
                if r["line"]:
                    assert r["path"] in origin and source==trace["source"][r["line"]-1]
                if frame["changes"]:
                    (k,a,b),=frame["changes"]
                    assert effect==f"칸 x{k}　{a} → {b}"
                else:
                    assert effect==("반환값 140점" if n==425 else "값이 바뀐 레지스터가 없습니다.")
            assert tab.locator("#end").is_disabled()
            tab.locator("#home").click()
            tab.locator("#end").click()
            assert "140점" in tab.locator("#effect").text_content()
        browser.close()
    assert not errors and urls and all(url.startswith("file:") for url in urls)
    info=dict(page=digest(VIEW),steps=len(observed),widths=[360,1080],external=0)
    if not SCREEN.exists():
        driver.sealed(SCREEN,info)
    assert read(SCREEN)==info
    print(info)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
