"""Offline inspection of paired outcomes. No script or font loads from outside."""
from pathlib import Path
import json,sys
from trial_approval import OUT,ROOT,SUITE,read,digest,seal
from trace_approval import build
VIEW=OUT/"OMNIS_정확한변경.html"
WIDTHS=[360,1080]
ARMS=["focus","split"]
GROUPS=["open","located","ask"]


def render():
    a=read(OUT/"acceptance.json")
    trace=read(OUT/"trace.json")
    assert build()==trace
    data=dict(summary=a["groups"],tasks=trace["tasks"],diff=trace["groups"])
    text=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=Path(__file__).with_name("approval_view.html").read_text("utf8")
    assert template.count("/*TRIAL*/null")==1
    return template.replace("/*TRIAL*/null",text).encode()


def check():
    from playwright.sync_api import sync_playwright
    errors=[]
    rows=read(OUT/"trace.json")["tasks"]
    groups=read(OUT/"acceptance.json")["groups"]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                            headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
        for width in WIDTHS:
            tab.set_viewport_size(dict(width=width,height=1000))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(ROOT/"build"/f"approval-{width}.png"))
            counter=0
            for g in GROUPS:
                tab.locator(f"[data-kind={g}]").click()
                assert tab.locator(f"[data-kind={g}]").get_attribute("aria-pressed")=="true"
                items=[r for r in rows if r["group"]==g]
                assert tab.locator("#cases option").count()==len(items)
                for k,arm in enumerate(ARMS):
                    r=groups[g]["arms"][arm]
                    assert tab.locator(".score").nth(k).inner_text()==f'{r["done"]} / {r["count"]}'
                    cost=tab.locator(".unit").nth(k).inner_text()
                    assert cost==(f'{r["perSuccess"]["ms"]/1000:.2f}초' if r["done"] else "산출 불가")
                for row in items:
                    tab.locator("#cases").select_option(str(row["case"]))
                    assert tab.locator("#request").inner_text()==row["request"]
                    for j,pair in enumerate(row["pairs"]):
                        tab.locator(".round").nth(j).click()
                        for k,run in enumerate(pair["rows"]):
                            part=tab.locator("#runs article").nth(k)
                            assert part.locator("h3").inner_text()==run["status"]
                            assert part.locator("li").all_text_contents()==run["actions"]
                            assert f'{run["stats"]["ms"]:.3f}' in part.inner_text()
                            if run["observed"]:
                                assert run["observed"]["path"] in part.inner_text()
                            if run["asked"]:
                                assert run["asked"] in part.inner_text()
                            counter+=1
                        tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                tab.locator("#difference").check()
                expected=sum(any(p["rows"][0]["ok"]!=p["rows"][1]["ok"] for p in v["pairs"]) for v in items)
                assert tab.locator("#cases option").count()==expected
                assert tab.locator("#empty").is_visible()==(expected==0)
                tab.locator("#difference").uncheck()
            assert counter==128
            tab.locator("[data-kind=open]").click()
            tab.locator("#cases").select_option("1")
            tab.locator("#partner").click()
            assert tab.locator("#cases").input_value()=="17"
            tab.locator("#partner").click()
            assert tab.locator("#cases").input_value()=="1"
        b.close()
    assert not errors,errors
    return dict(widths=WIDTHS,external=0,requests=len(rows),attemptsPerWidth=128,view=digest(VIEW))


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    if "--screen" in sys.argv:
        data=check()
        path=OUT/"screen.json"
        if not path.exists(): seal(path,data)
        assert data==read(path)
        print(data)
    else:
        body=render()
        if not VIEW.exists(): VIEW.write_bytes(body)
        assert VIEW.read_bytes()==body
        print(digest(VIEW))
