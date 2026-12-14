"""Standalone, offline, drill-down evidence. The viewer never executes model text."""
import json,sys
from pathlib import Path
import trial_scalar as t
from trial_scalar import OUT,read,digest,lines,seal
TEMPLATE=Path(__file__).with_name("scalar_view.html")
VIEW=OUT/"OMNIS_값과사용처.html"

def data():
    scores=read(OUT/"scores.json")
    sessions=scores["sessions"]
    logs=lines(t.LOG)
    tasks=[]
    for i,(p,c) in enumerate(zip(read(t.PROJECTS)["projects"],read(t.SUITE)["cases"],strict=True)):
        group=c["group"]
        runs=[]
        if group=="ask":scope="어느 기능을 바꿀지 정해지지 않아 저장 전에 질문해야 합니다."
        else:
            side=c["side"]
            before=p["old"] or "빈 문자열"
            positions=" 또는 ".join(map(str,c["allow"]))
            scope=(f'{p["entries"][side]}만 {before} → {c["new"]}. {p["entries"][1-side]} 유지. '
                   f'허용 위치는 {p["modules"][side]}::{p["leaf"]} 안의 {positions}번 중 한 곳입니다.')
        for row,r in zip(sessions,logs,strict=True):
            if i!=r["project"]:continue
            if row["wrong"]:label="잘못 저장"
            elif row["ok"]:label="저장 없이 질문" if group=="ask" else "정확히 완료"
            elif row["asked"]:label="수정 없이 질문"
            else:label="미완료"
            extra={}
            if r["verdict"]["saved"]:
                change,=r["history"][-1]["ticket"]["plan"]["changes"]
                owner=change["owner"]
                verdict=r["verdict"]
                extra=dict(path=t.v.name(owner)+" · "+str(change["at"])+"번",
                    before=verdict["original"][0],want="질문 필요" if group=="ask" else verdict["wanted"][0],
                    after=verdict["observed"][0])
            runs.append(dict(row,label=label,history=r["history"],**extra))
        assert len(runs)==4
        tasks.append(dict(case=i+1,group=group,scope=scope,request=c["steps"][0]["request"],runs=runs,
                          source=(t.BASE/str(i)/"app.omni").read_text("utf8")))
    return dict(groups=scores["groups"],tasks=tasks)

def render():
    payload=json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*RESULT*/null")==1
    return template.replace("/*RESULT*/null",payload).encode()

def check():
    from playwright.sync_api import sync_playwright
    assert render()==VIEW.read_bytes()
    model=data()
    faults=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:faults.append(str(err)))
        tab.on("request",lambda req:None if req.url.startswith("file:") else faults.append(req.url))
        tab.goto(VIEW.as_uri())
        for width in (360,1080):
            tab.set_viewport_size(dict(width=width,height=940))
            visits=0
            for k,g in model["groups"].items():
                tab.locator(f'button[value="{k}"]').click()
                for j,arm in enumerate(t.ARMS):
                    a=g["arms"][arm]
                    panel=tab.locator("#cards article").nth(j)
                    assert panel.locator("strong").inner_text()==f'{a["done"]} / {a["count"]}회'
                    assert ("산출 불가" in panel.inner_text())==(a["done"]==0)
                for item in model["tasks"]:
                    if item["group"]!=k:continue
                    tab.select_option("#case",str(item["case"]))
                    assert tab.locator("#request").inner_text()==item["request"]
                    for seed in (17,91):
                        tab.select_option("#round",str(seed))
                        tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth"),(width,k,item["case"])
                        assert "undefined" not in tab.locator("body").inner_text()
                        for j,arm in enumerate(t.ARMS):
                            row,=[r for r in item["runs"] if r["seed"]==seed and r["arm"]==arm]
                            panel=tab.locator("#runs article").nth(j)
                            assert panel.locator(".run").inner_text()==row["label"]
                            assert panel.locator("details").count()==len(row["history"])
                            assert str(row["stats"]["input"])+" / "+str(row["stats"]["output"]) in panel.inner_text()
                            visits+=1
            assert visits==56
        browser.close()
    assert not faults,faults
    return dict(view=digest(VIEW),widths=[360,1080],requests=14,attemptsPerWidth=56,external=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert render()==VIEW.read_bytes()
    else:
        doc=check()
        seal(OUT/"screen.json",doc)
        print(doc)
