"""Offline, independent view. Check all 64 outcomes against the scored rows."""
from pathlib import Path
import json,sys
import trial_binding as t
from trial_binding import OUT,read,seal,digest

TEMPLATE=Path(__file__).with_name("binding_view.html")
VIEW=OUT/"OMNIS_항목검증.html"
WIDTHS=[360,1080]

def content():
    scores=read(OUT/"scores.json")
    cases=read(t.SUITE)["cases"]
    projects=read(t.PROJECTS)["projects"]
    indexed={(r["case"],r["seed"],r["arm"]):r for r in scores["sessions"]}
    assert len(indexed)==64
    tasks=[]
    for i,(c,p) in enumerate(zip(cases,projects,strict=True),1):
        def one(seed,arm):
            row=indexed[i,seed,arm]
            path=None
            if row["actual"]:
                side,pos,value=row["actual"]
                path=p["names"][side]+"::"+p["branches"][side][pos][0]
            if row["wrong"]:label="잘못 저장"
            elif row["ok"]:label="저장 없이 확인" if c["group"]=="ask" else "정확히 완료"
            elif row["asked"]:label="변경하지 않고 질문"
            else:label="미완료"
            return dict(row,label=label,path=path)
        pairs=[[one(seed,arm) for arm in t.ARMS] for seed in t.SEEDS]
        scope="바꿀 기능은 "+p["roles"][c["role"]]+"입니다. "
        if c["reason"]=="mismatch":
            scope+=f'기존 조건은 {c["expected"]}원인데 실제 값은 {p["old"]}원입니다. 저장 없이 확인해야 합니다.'
        elif c["reason"]=="foreign":
            scope="물건의 가격에 따라 요금을 달리 적용할 정보가 없습니다. 금액이 우연히 같아도 저장 없이 확인해야 합니다."
        else:
            scope+="다음 중 한 곳만 바꾸고 나머지 동작과 공통 계산을 보존해야 합니다. "+" 또는 ".join(pairs[0][0]["allowed"])
        tasks.append(dict(case=i,request=c["steps"][0]["request"],scope=scope,group=c["group"],rounds=pairs))
    return dict(groups=scores["groups"],tasks=tasks,prompt=read(t.LOCK)["prompt"])

def render():
    body=json.dumps(content(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*RESULT*/null")==1
    return template.replace("/*RESULT*/null",body).encode()

def check():
    from playwright.sync_api import sync_playwright
    assert render()==VIEW.read_bytes()
    model=content()
    faults=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                   headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:faults.append(str(err)))
        tab.on("request",lambda req:faults.append(req.url) if not req.url.startswith("file:") else None)
        for width in WIDTHS:
            tab.set_viewport_size(dict(width=width,height=980))
            tab.goto(VIEW.as_uri())
            assert not faults,faults
            tab.screenshot(path=str(t.ROOT/"build"/f"binding-{width}.png"))
            total=0
            for g in ("open","located","ask"):
                tab.locator(f'[data-g="{g}"]').click()
                assert tab.locator("#prompt").text_content()==model["prompt"]
                tasks=[x for x in model["tasks"] if x["group"]==g]
                assert tab.locator("#choices button").count()==len(tasks)
                for k,a in enumerate(t.ARMS):
                    stats=model["groups"][g]["arms"][a]
                    assert tab.locator(".score").nth(k).inner_text()==f'{stats["done"]} / {stats["count"]}'
                    unit=tab.locator(".unit").nth(k).inner_text()
                    assert unit==("산출 불가" if not stats["done"] else f'{stats["perSuccess"]["ms"]/1000:.2f}초')
                for task in tasks:
                    tab.locator('[data-id="'+str(task["case"])+'"]').click()
                    for seq,pair in enumerate(task["rounds"]):
                        tab.locator(".round").nth(seq).click()
                        assert tab.locator("#quote").text_content()==task["request"]
                        assert tab.locator("#scope").text_content()==task["scope"]
                        notes=pair[1]["checks"] or pair[0]["checks"]
                        quotes=notes[0]["quotes"] if notes else {}
                        assert tab.locator("mark").count()==len(quotes)
                        for name,q in quotes.items():assert tab.locator("mark."+name).inner_text()==q["text"]
                        for k,row in enumerate(pair):
                            panel=tab.locator("#runs article").nth(k)
                            assert panel.locator(".decision").inner_text()==row["label"]
                            if row["path"]:assert panel.locator(".path").inner_text()==row["path"]
                            assert panel.locator(".review").count()==len(row["checks"])
                            assert str(row["stats"]["input"])+" / "+str(row["stats"]["output"]) in panel.inner_text()
                            total+=1
                        tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                tab.locator("#only").check()
                wanted=sum(any(x["ok"]!=y["ok"] for x,y in v["rounds"]) for v in tasks)
                assert tab.locator("#choices button").count()==wanted
                assert tab.locator("#empty").is_visible()==(wanted==0)
                assert "undefined" not in tab.locator("body").inner_text()
            assert total==64
        browser.close()
    assert not faults,faults
    return dict(view=digest(VIEW),widths=WIDTHS,requests=16,attemptsPerWidth=64,external=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--screen" in sys.argv:
        doc=check()
        path=OUT/"screen.json"
        if not path.exists():seal(path,doc)
        assert doc==read(path)
        print("PASS",doc)
    else:
        body=render()
        if not VIEW.exists():VIEW.write_bytes(body)
        assert body==VIEW.read_bytes()
        print("PASS",digest(VIEW))
