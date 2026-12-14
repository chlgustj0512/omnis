"""Inspect aggregate denominators, individual transcripts and retained behavior offline."""
from pathlib import Path
import sys,json
import trial_side as t
import judge_public
from trial_side import OUT,ROOT,read,lines,digest,seal
TEMPLATE=Path(__file__).with_name("side_trials.html")
VIEW=OUT/"OMNIS_미리보기실험.html"

def data():
    scores=read(OUT/"scores.json")
    tasks=[]
    holds=read(OUT/"holds.json")
    review={(r["case"],r["seed"],r["arm"]):r for r in holds["details"]}
    sessions=list(zip(scores["sessions"],lines(t.LOG),strict=True))
    paths=read(OUT/"paths.json")
    pathrows={(x["case"],x["arm"],x["seed"]):x for x in paths["details"]}
    for i,(p,c) in enumerate(zip(read(t.PROJECTS)["projects"],read(t.SUITE)["cases"],strict=True)):
        runs=[];group=c["group"]
        if group=="ask":scope="빠진 정보는 "+c["missing"]+"입니다. "+c["accept"]
        else:
            rules=[]
            for name,allowed,want in zip(p["entries"],c["allow"],c["wanted"],strict=True):
                if allowed:
                    choices=" 또는 ".join(map(str,allowed))
                    rules.append(f'{name} → {want} ({choices}번 허용)')
                else:rules.append(name+" 유지")
            scope=" · ".join(rules)+" · 입력이 0 이하인 경우 유지"
        for row,r in sessions:
            if i!=r["project"]:continue
            assert (row["case"],row["arm"],row["seed"])==(i+1,r["arm"],r["seed"])
            v=r["verdict"]
            extra={}
            accurate=v["complete"]
            if v["saved"]:
                changes=r["history"][-1]["ticket"]["plan"]["changes"]
                extra.update(path=" / ".join(t.v.name(x["owner"])+" · "+str(x["at"])+"번" for x in changes),
                    before=v["original"][0],want="선택 필요" if group=="ask" else v["wanted"][0],
                    after=v["observed"][0])
            if group=="ask":
                result=review[i+1,r["seed"],r["arm"]]
                accurate=result["result"]=="targeted"
                label={"targeted":"필요한 선택 질문","otherQuestion":"다른 질문","premature":"잘못 저장","limit":"미완료"}[result["result"]]
                why=result.get("reason","선택이 정해지기 전에 저장했습니다." if v["saved"] else "허용 횟수 안에 질문하지 못했습니다.")
            elif v["saved"]:
                label="정확히 완료" if accurate else "잘못 저장"
                extra["matrix"]=[]
                for j,entry in enumerate(p["entries"]):
                    matrix=[]
                    for ix,k in enumerate(judge_public.CHECK):
                        n=1+ix*2+j
                        matrix.append([str(k),v["original"][n],v["observed"][n],v["wanted"][n]])
                    extra["matrix"].append(dict(entry=entry,rows=matrix))
                why=("동작과 범위를 모두 지켰습니다." if accurate else
                     "출력은 맞았지만 허용한 위치를 지키지 못했습니다." if v["behavior"] else
                     "대표값은 맞았지만 입력별 검사를 통과하지 못했습니다." if v["observed"][0]==v["wanted"][0] else
                     "대표값부터 요청과 달랐습니다.")
            elif v["asked"]:
                label="수정 없이 질문"
                why="수정에 필요한 정보가 있었지만 추가로 물었습니다."
            else:
                label="미완료"
                why="허용된 응답 횟수 안에 변경을 확정하지 못했습니다."
            if group!="ask":
                progress=pathrows[i+1,r["arm"],r["seed"]]
                extra["progress"]={"complete":"정확한 사본 확정","correctUnsigned":"정확한 제안이 있었지만 완료하지 못함",
                        "wrongSaved":"잘못된 사본 확정","wrongUnsigned":"요청과 다른 제안만 만들고 미확정",
                        "rejected":"제안했지만 미리보기 전에 거절됨","neverProposed":"수정 제안까지 가지 못함"}[progress["reason"]]
            runs.append(dict(row,history=r["history"],label=label,why=why,accurate=accurate,**extra))
        assert len(runs)==4
        tasks.append(dict(case=i+1,group=group,scope=scope,request=c["steps"][0]["request"],runs=runs,
                          source=(t.BASE/str(i)/"app.omni").read_text("utf8")))
    seen={g:{a:sum(bool(r["delivered"]) for r,_ in sessions if r["arm"]==a and r["group"]==g) for a in t.ARMS}
          for g in scores["groups"]}
    return dict(groups=scores["groups"],tasks=tasks,evidence=read(OUT/"contrast.json")["groups"],
                holds=holds["byArm"],seen=seen,paths=paths["groups"])

def render():
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*RESULT*/null")==1
    return template.replace("/*RESULT*/null",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")).encode()

def check(screens=False):
    from playwright.sync_api import sync_playwright
    from display_side import EDGE
    assert render()==VIEW.read_bytes()
    model=data()
    faults=[]
    checks=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:faults.append(str(err)))
        tab.on("request",lambda req:None if req.url.startswith("file:") else faults.append(req.url))
        tab.goto(VIEW.as_uri())
        for width in (360,1120):
            tab.set_viewport_size(dict(width=width,height=940))
            visits=0
            for k,g in model["groups"].items():
                tab.locator(f'#groups button[value="{k}"]').click()
                if screens and k=="open":tab.screenshot(path=ROOT/"build/sidework"/f"tasks{width}.png")
                for j,arm in enumerate(t.ARMS):
                    a=g["arms"][arm]
                    panel=tab.locator("#cards article").nth(j)
                    passed=model["holds"][arm]["targeted"] if k=="ask" else a["done"]
                    assert panel.locator("strong").inner_text()==f'{passed} / {a["count"]}회'
                    if k!="ask":assert ("산출 불가" in panel.inner_text())==(a["done"]==0)
                for item in model["tasks"]:
                    if item["group"]!=k:continue
                    b=tab.locator('#map button[value="'+str(item["case"])+'"]')
                    b.click()
                    assert b.get_attribute("aria-current")=="true"
                    assert b.locator("span.ok").count()==sum(r["accurate"] for r in item["runs"])
                    assert tab.locator("#request").inner_text()==item["request"]
                    checks+=1
                    for seed in (17,91):
                        tab.select_option("#round",str(seed))
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth"),(width,k,item["case"])
                        assert "undefined" not in tab.locator("body").inner_text()
                        for j,arm in enumerate(t.ARMS):
                            row,=[r for r in item["runs"] if r["seed"]==seed and r["arm"]==arm]
                            panel=tab.locator("#runs article").nth(j)
                            assert panel.locator(".run").inner_text()==row["label"]
                            assert panel.locator("details").count()==len(row["history"])
                            assert str(row["stats"]["input"])+" / "+str(row["stats"]["output"]) in panel.inner_text()
                            expected=sum(x[2]!=x[3] for g in row.get("matrix",[]) for x in g["rows"])
                            assert panel.locator("tr.bad").count()==expected
                            visits+=1
            assert visits==56
        browser.close()
    assert not faults and checks==28,faults
    return dict(view=digest(VIEW),widths=[360,1120],requests=14,attemptsPerWidth=56,external=0,mapChecks=checks)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert render()==VIEW.read_bytes()
    else:
        doc=check("--screens" in sys.argv)
        if "--record" in sys.argv and not (OUT/"screen.json").exists():seal(OUT/"screen.json",doc)
        assert doc==read(OUT/"screen.json")
        print(doc)
