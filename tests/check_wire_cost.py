"""The page reads only sealed model records. It has no network or write interface."""
from test_wire_profile import ROOT,OUT,json,digest,save,get,sys
from trial_wire_query import CASES,shared
from wire_expected import GOLD
from itertools import product
from decimal import Decimal,ROUND_HALF_UP
PAGE=OUT/"OMNIS_AI검색비용.html"
TEMPLATE=ROOT/"tests/wire_cost.html"
def data():
    answers=[]
    for k in ("query","menu"):
        for r in get(k)["rows"]:
            answers.append(dict({v:r[v]for v in ("arm","model","seed","index","outcome","selected","actual","cold")},
                                raw=r["reply"]["answer"]))
    assert len(answers)==384 and len(get("menu")["changed"])==10
    return dict(questions=CASES,runs=list(product(shared.MODELS,shared.SEEDS)),gold=GOLD,
                changed=get("menu")["changed"],rows=answers)
def render():return TEMPLATE.read_text("utf8").replace("__DATA__",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    db=data();errors=[];urls=[]
    arms=("filter","tag","all","focused")
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                              headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            for j,group in enumerate(("all","prior","fresh","changed")):
                p.locator("#set").select_option(group)
                for step,unit in enumerate(("actual","o200k_base","cl100k_base","qwen")):
                    mode=("all","found")[(j+step)%2]
                    model=["all",*shared.MODELS][(j+step)%3]
                    for label,opt in (("base",mode),("model",model),("unit",unit)):p.locator("#"+label).select_option(opt)
                    values=[]
                    for arm in arms:
                        rows=[r for r in db["rows"] if r["arm"]==arm and model in ("all",r["model"])and
                            (group=="all" or group=="fresh"and r["index"]>=12 or group=="prior" and r["index"]<12
                             or group=="changed"and r["index"]in db["changed"])]
                        cost=sum(r["actual"]if unit=="actual"else r["cold"][unit] for r in rows)
                        count=sum(r["outcome"]=="found"or mode=="all"and r["outcome"]=="hold"for r in rows)
                        v="계산 불가" if not count else format((Decimal(cost)/count).quantize(Decimal(".01"),rounding=ROUND_HALF_UP),",.2f")+" 토큰"
                        values.append(v)
                    assert p.locator("#chart .value").all_text_contents()==values
            for i,(model,seed) in enumerate(db["runs"]):
                p.locator("#run").select_option(str(i))
                for j in range(24):
                    p.locator("#case").select_option(str(j))
                    assert p.locator("#question").text_content()==CASES[j][1]
                    expected={r["arm"]:r["raw"]for r in db["rows"] if (r["model"],r["seed"],r["index"])==(model,seed,j)}
                    assert p.locator("code").all_text_contents()==[expected[k]for k in arms]
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(s.startswith("file:")for s in urls)
    return dict(widths=[360,1080],answers=384,filters=16,page=digest(PAGE),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check();print(result)
        if "--record"in sys.argv:save("cost-screen",result)
