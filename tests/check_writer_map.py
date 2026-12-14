"""Export a standalone score explorer. Check all displayed cost combinations offline."""
from test_writer import ROOT,OUT,get,save,sys,digest,Path
from trial_count import MODELS,SEEDS,CASES,wire,view
from count_expected import GOLD
from itertools import product
from decimal import Decimal, ROUND_HALF_UP

PAGE=OUT/"OMNIS_수정한건의비용.html"
TEMPLATE=ROOT/"tests/writer_map.html"
def render():
    data=dict(questions=[[n,text,g,view(tag).panel()["rows"]]for (tag,n,text),g in zip(CASES,GOLD,strict=True)])
    for exp in ("count","typed"):
        d=get(exp)
        results={(t["index"],t["model"],t["seed"],t["arm"]):t["picked"]for t in d["trials"]}
        assert len(results)==96
        data[exp]=dict(summary=d["summary"],items=[
           [i,m,s,*[results[i,m,s,a]for a in d["summary"]]]for i,m,s in product(range(12),MODELS,SEEDS)])
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()

def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    errors=[];traffic=[];cases=questions=0
    with sync_playwright()as pw:
        exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser=pw.chromium.launch(executable_path=str(exe) if exe.exists() else None,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:errors.append(str(err)))
        tab.on("request",lambda req:traffic.append(req.url))
        for width in (375,1120):
            tab.set_viewport_size(dict(width=width,height=920))
            tab.goto(PAGE.as_uri())
            tab.locator("details").evaluate("d=>d.open=true")
            for exp in ("count","typed"):
                tab.locator("#arm").select_option(value=exp)
                d=get(exp)
                for model in ("both",*MODELS):
                    tab.locator("#model").select_option(value=model)
                    for goal,unit in product(("edit","correct"),("o200k_base","cl100k_base","qwen","live")):
                        tab.locator("#goal").select_option(value=goal)
                        tab.locator("#unit").select_option(value=unit)
                        totals=tab.locator("#cards strong").all_text_contents()
                        for value,stats in zip(totals,d["summary"].values(),strict=True):
                            row=stats[model]
                            n=row["edited"]+(row["hold"] if goal=="correct" else 0)
                            count=row["modelTotal"] if unit=="live" else row["audit"][unit]
                            exact=format((Decimal(count)/n).quantize(Decimal(".01"),rounding=ROUND_HALF_UP),",.2f")
                            assert value==exact+" 토큰",(value,exact)
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        cases+=1
                    for i,(_,_,q)in enumerate(CASES):
                        tab.locator("#item").select_option(value=str(i))
                        assert tab.locator("#question").text_content()==q
                        assert tab.locator("#changes tr").count()==len(view(CASES[i][0]).rows())
                        rows=tab.locator("#outputs tr").evaluate_all("r=>r.map(t=>Array.from(t.cells).slice(1).map(c=>c.textContent))")
                        def answer(p):return "거절"if p is None else ", ".join(map(str,p))if p else "보류"
                        picks={(r["model"],r["seed"],r["arm"]):answer(r["picked"])for r in d["trials"]if r["index"]==i}
                        assert rows==[[picks[m,s,a]for a in d["summary"]] for m,s in product(MODELS,SEEDS)if model in (m,"both")]
                        assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        questions+=1
                tab.locator("#model").select_option(value="both")
                tab.locator("#goal").select_option(value="edit")
                tab.locator("#unit").select_option(value="o200k_base")
                tab.screenshot(path=str(ROOT/f"tmp/writer-{exp}-{width}.png"),full_page=True)
        browser.close()
    assert not errors and all(x.startswith("file:")for x in traffic),(errors,traffic)
    return dict(costs=cases,questions=questions,widths=[375,1120],sha256=digest(PAGE),externalRequests=0)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        item=check();save("screen-final",item);print(item)
