"""Expand an individual request or recombine real comparison rows, fully offline."""
from trial_contrast import *
from itertools import product
PAGE=OUT/"OMNIS_계산예시.html"
TEMPLATE=Path(__file__).with_name("contrast_panel.html")
def label(r):
    if r["complete"]:return "정확히 완료"
    if r["saved"]:return "잘못 저장"
    if r.get("answered"):return "필요한 질문"
    return {"ask-basis":"기준 질문","ask-target":"대상 질문","disagreement":"해석 불일치로 보류"}.get(r["reason"],"보류")
def cards():
    records=lines(LOG);answers=lines(RESPONSES)
    projects=read(PROJECTS)["projects"]
    for i,case in enumerate(read(SUITE)["cases"]):
        job,=case["steps"];c=projects[i]
        if case["group"]=="ask":goal=ph.core.QUESTIONS[job["question"]]
        else:
            x,y=c["axes"]
            goal=" · ".join([c["roles"][job["side"]],["한 번만",x,y,x+" × "+y][job["index"]],f'{job["old"]} → {job["new"]}{c["unit"]}'])
        card=dict(q=job["request"],group=case["group"],goal=goal,rows=[])
        for a in ARMS:
            r,=[r for r in records if r["project"]==i and r["route"]==a]
            replies=[e for e in answers if e["project"]==i and e["route"]==a]
            item=dict(label=label(r),ms=r["ms"],calls=len(r["calls"]),answers=[e["reply"]["answer"] for e in replies],
                      inputTokens=r["inputTokens"],outputTokens=r["outputTokens"])
            if r["complete"]:
                change,=r["review"]["plan"]["changes"]
                item["changed"]=f'{change["alias"]}의 {change["function"]} · {change["position"]}번째 수만 변경 · 14개 결과와 허용 범위 확인'
            card["rows"].append(item)
            if a=="examples" and len(replies)==2:card["tool"]=replies[1]["messages"][-1]["content"]
        yield card
def render():
    payload=dict(stats=read(OUT/"trial.json")["summary"],cases=list(cards()),demo=read(OUT/"checks.json")["demos"])
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(payload).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    signals=[];urls=[]
    data=read(OUT/"trial.json")["summary"];tasks=list(cards())
    with sync_playwright()as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:signals.append(str(e)))
        page.on("request",lambda r:urls.append(r.url))
        for w in (360,1080):
            page.set_viewport_size(dict(width=w,height=1120));page.goto(PAGE.as_uri())
            assert not signals,signals
            assert "1가지" in page.locator("#answer").inner_text()
            page.locator("#best").click()
            assert page.locator("#matrix .on").count()==2 and "4가지"in page.locator("#answer").inner_text()
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=ROOT/"tmp"/f"contrast-{w}.png")
            for keep in product((0,1),repeat=3):
                for j,b in enumerate(keep):page.locator("#matrix input").nth(j).set_checked(bool(b))
                text=page.locator("#answer").inner_text()
                if not sum(keep):assert "골라" in text
                else:assert str(2**(keep[1]+keep[2]))+"가지"in text
            page.locator("#reset").click()
            for g in GROUPS:
                page.select_option("#group",g)
                for include in (False,True):
                    page.locator("#setup").set_checked(include)
                    for j,a in enumerate(ARMS):
                        stat=data[g][a]
                        text=page.locator("#totals article").nth(j).inner_text()
                        assert f'{stat["asked"] if g=="ask" else stat["success"]} / {stat["tasks"]}'in text
                        if stat["perSuccess"]:
                            ms=stat["perSuccess"]["includingSetupMs" if include else "ms"]
                            assert f"{ms/1000:.2f}초" in text
                        elif g!="ask":assert "산출 불가"in text
                group=[r for r in tasks if r["group"]==g]
                assert page.locator("details").count()==len(group)
                page.locator("details").evaluate_all("items=>items.forEach(el=>el.open=true)")
                for j,x in enumerate(group):
                    text=page.locator("details").nth(j).text_content()
                    assert x["q"] in text and x["goal"]in text
                    for r in x["rows"]:
                        assert all(a in text for a in r["answers"])
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert not signals and all(u.startswith("file:")for u in urls)
    return dict(page=digest(PAGE),widths=[360,1080],requests=len(tasks),combinations=8,external=0)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check()
        driver.sealed(OUT/("screen-"+digest(PAGE)[:10]+".json"),result);print(result)
