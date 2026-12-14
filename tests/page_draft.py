"""Offline inspection of paired outcomes. No script or font loads from outside."""
from pathlib import Path
from unittest.mock import patch
import page_spaced as previous
import json,sys
from trial_draft import OUT,ROOT,SUITE,PROJECTS,LOCK,f,read,digest,seal
from measure_draft import timeline as build
VIEW=OUT/"OMNIS_정확한변경.html"
WIDTHS=[360,1080]
ARMS=["focus","split"]
GROUPS=["open","located","ask"]


def examples():
    with patch.multiple(previous,OUT=OUT,SUITE=SUITE,PROJECTS=PROJECTS):
        return previous.examples()


def render():
    a=read(OUT/"acceptance.json")
    trace=read(OUT/"trace.json")
    assert build()==trace
    stages=read(OUT/"stages.json")
    joint=read(OUT/"accounting.json")["joint"]
    tasks=trace["tasks"]
    assert len(joint)==64
    for pair in joint:
        def outcome(i):
            match,=[p for p in tasks[i]["pairs"] if p["seed"]==pair["seed"]]
            return match["rows"][ARMS.index(pair["arm"])]["ok"]
        i=pair["case"]-1
        assert pair["clear"]==outcome(i) and pair["hold"]==outcome(i+16)
        assert pair["both"]==(outcome(i) and outcome(i+16))
    data=dict(joint=joint,labels=stages["labels"],breakdown=stages["groups"],summary=a["groups"],tasks=trace["tasks"],diff=trace["groups"],examples=examples(),prompt=read(LOCK)["prompt"])
    transfer=read(OUT/"transfer"/"scores.json")
    data["transfer"]=dict(transfer,requests=[x["steps"][0]["request"] for x in read(OUT/"transfer"/"cases.json")["cases"]])
    data["challenge"]=read(OUT/"challenge"/"results.json")["groups"]
    text=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=Path(__file__).with_name("draft_view.html").read_text("utf8")
    assert template.count("/*TRIAL*/null")==1
    return template.replace("/*TRIAL*/null",text).encode()


def check():
    from playwright.sync_api import sync_playwright
    errors=[]
    rows=read(OUT/"trace.json")["tasks"]
    groups=read(OUT/"acceptance.json")["groups"]
    examplesByCase=examples()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                            headless=True,chromium_sandbox=True)
        tab=b.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
        for width in WIDTHS:
            tab.set_viewport_size(dict(width=width,height=1000))
            tab.goto(VIEW.as_uri())
            tab.screenshot(path=str(ROOT/"build"/f"draft-{width}.png"))
            counter=0
            for g in GROUPS:
                tab.locator(f"[data-kind={g}]").click()
                assert tab.locator(f"[data-kind={g}]").get_attribute("aria-pressed")=="true"
                items=[r for r in rows if r["group"]==g]
                assert tab.locator("#cases option").count()==len(items)
                assert tab.locator("#caution").is_visible()==(g!="ask")
                assert tab.locator("#interrupted").is_visible()==(g=="ask")
                if g!="ask":
                    for arm in ARMS:
                        assert str(groups["ask"]["arms"][arm]["wrong"])+"회" in tab.locator("#caution").inner_text()
                for k,arm in enumerate(ARMS):
                    r=groups[g]["arms"][arm]
                    assert tab.locator(".score").nth(k).inner_text()==f'{r["done"]} / {r["count"]}'
                    pairs=[r for r in read(OUT/"accounting.json")["joint"] if r["group"]==g and r["arm"]==arm]
                    if pairs:
                        assert tab.locator(".joint").nth(k).inner_text()==f'{sum(r["both"] for r in pairs)} / {len(pairs)}회'
                    else:assert tab.locator(".joint").count()==0
                    cost=tab.locator(".unit").nth(k).inner_text()
                    if g=="ask" and k==0:assert cost=="전체 확인 불가"
                    else:assert cost==(f'{r["perSuccess"]["ms"]/1000:.2f}초' if r["done"] else "산출 불가")
                stages=read(OUT/"stages.json")
                assert tab.locator(".stage").count()==(0 if g=="ask" else len(stages["labels"])*2)
                if g!="ask":
                    for k,arm in enumerate(ARMS):
                        view=tab.locator("#summary article").nth(k)
                        for n,(key,label) in enumerate(stages["labels"].items()):
                            group=stages["groups"][g][arm][key]
                            assert label in view.locator(".stage").nth(n).text_content()
                            assert str(group["n"])+"회 · " in view.locator(".stage").nth(n).text_content()
                for row in items:
                    tab.locator("#cases").select_option(str(row["case"]))
                    assert tab.locator("#request").inner_text()==row["request"]
                    if g=="open":
                        example=examplesByCase[row["case"]-1]
                        tab.evaluate("document.querySelector('#compare').open=true")
                        for n,sample in enumerate(example["samples"]):
                            tab.locator("#sample").select_option(str(n))
                            vals=tab.locator("#compare td").all_text_contents()
                            assert vals==sample["before"]+sample["correct"]+sample["incorrect"]
                            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    else:
                        assert not tab.locator("#compare").is_visible()
                    assert tab.locator("#prompt").text_content()==read(LOCK)["prompt"]
                    for j,pair in enumerate(row["pairs"]):
                        tab.locator(".round").nth(j).click()
                        for k,run in enumerate(pair["rows"]):
                            part=tab.locator("#runs article").nth(k)
                            assert part.locator("h3").inner_text()==run["status"]
                            assert part.locator("li").all_text_contents()==run["actions"]
                            notes=part.locator(".notice").all_text_contents()
                            assert len(notes)==(len(pair["notes"]) if k==1 else 0)
                            for text,note in zip(notes,pair["notes"]):
                                op=note["action"]
                                assert str(op["old"])+"원" in text and str(op["new"])+"원" in text
                                assert note["site"] in text and ("검토안 전달" in text)==note["delivered"]
                            checks=part.locator(".proof").all_text_contents()
                            assert len(checks)==len(pair["checks"][k])
                            for text,note in zip(checks,pair["checks"][k]):
                                assert str(note["old"])+"원" in text and str(note["new"])+"원" in text
                                if note["question"]:assert note["question"] in text
                                for name,q in note["quotes"].items():
                                    assert tab.locator("#request mark."+name).inner_text()==q["text"]
                            assert tab.locator("#request").inner_text()==row["request"]
                            clues=part.locator(".clues").inner_text()
                            if run["evidence"]:
                                assert all(q in clues for q in run["evidence"]["phrases"])
                            else: assert "편집 후보 없음" in clues
                            assert ("모델을 부르기 전에" in tab.locator("#mode").inner_text())==(pair["mode"]=="early")
                            decision=pair["rows"][1]["policy"]
                            assert tab.locator("#reason").inner_text()==decision["reason"]
                            assert tab.locator("#events").inner_text()==(" → ".join(decision["events"]) or "별도 단서 없음")
                            assert row["condition"] in tab.locator("#predicate").inner_text()
                            assert part.locator(".branch").count()==(3 if run["observed"] else 0)
                            assert all(v in tab.locator("#rule").text_content() for v in row["allowed"])
                            assert f'{run["stats"]["ms"]:.3f}' in part.inner_text()
                            if run["observed"]:
                                assert run["observed"]["path"] in part.inner_text()
                            if run["asked"]:
                                assert run["asked"] in part.inner_text()
                            counter+=1
                        mate=rows[(row["case"]-1+16)%32]
                        assert tab.locator("#pairedPrompt").text_content()==mate["request"]
                        assert tab.locator("#partnerResults").all_text_contents()==[" · ".join(r["status"] for r in mate["pairs"][j]["rows"])]
                        tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                tab.locator("#difference").check()
                expected=sum(any(p["rows"][0]["ok"]!=p["rows"][1]["ok"] for p in v["pairs"]) for v in items)
                assert tab.locator("#cases option").count()==expected
                assert tab.locator("#empty").is_visible()==(expected==0)
                tab.locator("#difference").uncheck()
                tab.locator("#lists").check()
                expected=sum(any(p["delivered"] for p in v["pairs"]) for v in items)
                assert tab.locator("#cases option").count()==expected
                assert tab.locator("#empty").is_visible()==(expected==0)
                tab.locator("#lists").uncheck()
                assert "undefined" not in tab.locator("body").inner_text()
            assert counter==128
            tab.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
            assert tab.locator(".transferRun").count()==16
            for idx,a in enumerate(ARMS):
                v=read(OUT/"transfer"/"scores.json")["arms"][a]
                assert tab.locator(".otherDone").nth(idx).inner_text()==f'{v["done"]} / 8회'
            for idx,name in enumerate(("normal","goal","site")):
                v=read(OUT/"challenge"/"results.json")["groups"][name]
                assert tab.locator(".submitted").nth(idx).inner_text()==f'{v["submitted"]}회'
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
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
