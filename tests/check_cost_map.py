from export_number_reader import ROOT,OUT,get,save,wire,TEMPLATE,digest
from review_number_cost import ai,UNITS,Fraction
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys
from decimal import Decimal, ROUND_HALF_UP
HTML=ROOT/"tests/cost_map.html"; PAGE=OUT/"OMNIS_과제당비용.html"
def render():
    a=get("cost")
    a["questions"]=[t for _,t in ai.QUESTIONS]
    head=TEMPLATE.read_text(encoding="utf8").split("#answer{")[0].replace("정확한 합계","과제당 비용")
    return HTML.read_text(encoding="utf8").replace("__HEAD__",head).replace("__DATA__",wire(a).replace("<",r"\u003c")).encode()

def check():
    assert PAGE.read_bytes()==render()
    d=get("cost");t=d["scores"]
    checks=0;errors=[];traffic=[]
    with sync_playwright() as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:traffic.append(req.url))
        for width in (375,1120):
            tab.set_viewport_size({"width":width,"height":920})
            tab.goto(PAGE.as_uri())
            for mode in ("live","control","archive"):
                tab.locator("#"+mode).click()
                tab.screenshot(path=str(ROOT/f"tmp/cost-{mode}-{width}.png"),full_page=True)
                if mode=="live":
                    variants={"all":t["선택복구"],**d["byModel"],**{str(x["excluded"]):x["cost"]for x in d["leaveOneQuestionOut"]}}
                elif mode=="archive":
                    variants={k:{s:t[s][k] for s in ("원문","이전전송","현재전송")}for k in t["원문"]}
                else:variants={"":t["값수정"]}
                for s,arms in variants.items():
                    if s:tab.locator("#subset").select_option(value=s)
                    for goal in ("수정당","정답당"):
                        tab.locator("#goal").select_option(value=goal)
                        for u in UNITS:
                            tab.locator("#unit").select_option(value=u)
                            actual=tab.locator("#items tr").evaluate_all("rows=>rows.map(r=>[...r.cells].slice(1).map(x=>x.textContent))")
                            want=[]
                            for k,stats in arms.items():
                                a=stats[u]
                                n=a["성공수"]+(a["보류정답"] if goal=="정답당" else 0)
                                want.append([f'{a["재시도" if mode=="control" else "총비용"]:,}',f'{n}/{a["과제수"]}',
                                    "계산 불가" if not n else format((Decimal(a["총비용"])/n).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP),",.2f")])
                            assert sorted(actual)==sorted(want),(mode,s,u,goal,actual,want)
                            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                            checks+=1
            tab.locator("details").evaluate("d=>d.open=true")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    assert not errors and all(t.startswith("file:") for t in traffic),(errors,traffic)
    rec=dict(widths=[375,1120],cases=checks,sha256=digest(PAGE),externalRequests=0)
    if "--record" in sys.argv:save("cost-screen",rec)
    print(rec)
if __name__=="__main__":
    if "--export" in sys.argv:PAGE.write_bytes(render())
    else:check()
