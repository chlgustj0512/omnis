"""Offline view of completed edits, unsuccessful attempts, and end-to-end costs."""
import json
from pathlib import Path
import sys

import page_reconsider
import trial_basis as trial
from trial_basis import OUT,read,lines,digest,driver

PAGE=OUT/"OMNIS_수량표현.html"
TEMPLATE=Path(__file__).with_name("basis.html")


def render():
    data=page_reconsider.study(trial)
    log=lines(trial.LOG)
    for task in data["tasks"]:
        for arm,row in zip(trial.ARMS,task["pair"],strict=True):
            orig,=[r for r in log if r["project"]==task["id"]-1 and r["route"]==arm]
            row["reads"]=orig["basisReads"]
    for g,arms in data["groups"].items():
        tasks=[t for t in data["tasks"] if t["group"]==g]
        for i,arm in enumerate(trial.ARMS):
            result=arms[arm]
            result["failureMs"]=round(sum(t["pair"][i]["ms"] for t in tasks if not t["pair"][i]["ok"]),3)
            if g=="single":
                assert result["failureMs"]==read(OUT/"paired.json")["summary"]["primary"][arm]["failed"]["includingSetupMs"]
            assert sum(t["pair"][i]["calls"] for t in tasks)==result["totals"]["includingSetupCalls"]
    raw=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return TEMPLATE.read_text("utf8").replace("__PAYLOAD__",raw).encode()


def check():
    from playwright.sync_api import sync_playwright
    seen,errors,urls=set(),[],[]
    assert PAGE.read_bytes()==render()
    stats=read(OUT/"trial.json")["groups"]
    cases=read(trial.SUITE)["cases"]
    rows=lines(trial.LOG)
    widths=[360,1080]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:urls.append(req.url))
        tab.set_default_timeout(4000)
        for width in widths:
            tab.set_viewport_size({"width":width,"height":980})
            tab.goto(PAGE.as_uri())
            for g in ("single","located","ask"):
                tab.locator("#"+g).click()
                ids=[i for i,c in enumerate(cases) if c["group"]==g]
                assert tab.locator("#list button").count()==len(ids)
                assert tab.locator("#per").is_visible()==(g!="ask")
                for i,arm in enumerate(trial.ARMS):
                    r=stats[g][arm]
                    key="asked" if g=="ask" else "success"
                    assert tab.locator("#"+arm).text_content()==f'{r[key]} / {r["tasks"]}'
                    for mode in (["total"] if g=="ask" else ["total","per"]):
                        tab.locator("#"+mode).click()
                        denominator=1 if mode=="total" else r["success"]
                        expected=f'{r["totals"]["includingSetupMs"]/denominator/1000:.2f}초' if denominator else "산출 불가"
                        assert tab.locator("#time td").nth(i).text_content()==expected
                for j in ids:
                    tab.locator("#case"+str(j+1)).click()
                    assert tab.locator("#request").text_content()==cases[j]["steps"][0]["request"]
                    for ix,arm in enumerate(trial.ARMS):
                        a,=[a for a in rows if a["project"]==j and a["route"]==arm]
                        card=tab.locator("#detail article").nth(ix)
                        assert card.locator(".ok").count()==int(a.get("answered",False) if g=="ask" else a["complete"])
                        assert ("다시 선택" in card.text_content())==bool(a["retries"])
                        if ix:
                            assert ("호출 안 함" in card.text_content())== (not a["basisReads"])
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    seen.add((width,j))
        browser.close()
    assert not errors and urls and all(x.startswith("file:") for x in urls),(errors,urls)
    assert len(seen)==len(cases)*len(widths)
    return dict(page=digest(PAGE),widths=widths,tasks=len(cases),external=0)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if not PAGE.exists():
        PAGE.write_bytes(render())
    assert PAGE.read_bytes()==render()
    if "--test" in sys.argv:
        value=check()
        driver.sealed(OUT/"screen.json",value)
        print(value)
