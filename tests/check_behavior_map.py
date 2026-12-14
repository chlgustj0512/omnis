"""Offline drill-down from aggregate costs to paired replies and checked changes."""
from package_behavior import *
from check_probes import proposal,catalog,edit,probe,lit,BOOK
from run_behavior import report
TEMPLATE=ROOT/"tests/behavior_map.html"
def demo():
    cfg=lit.flags(BOOK)
    context=catalog(cfg)
    checks=[s for i in range(17)for s in probe("앱::예약계산",i)]
    docs=[proposal(cfg,edit(context,2,3,6,j),checks)for j in (1,2)]
    data=[]
    for n,(a,b)in enumerate(zip(docs[0]["probes"],docs[1]["probes"],strict=True)):
        assert a["before"]==b["before"]
        row=list(map(int,[a["before"],a["after"],b["after"]]))
        assert row==([2*n+4]*3 if n<8 else [3*n+3,6*n+3,3*n+6])
        data.append(row)
    return data
def render():
    _,cs=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert report(rows)==get("trial")and digest(LOG)==get("audit")["raw"]
    sources=["\n\n".join(p.name+"\n"+p.read_text("utf8")for p in sorted((BASE/str(i)).glob("*.omni")))for i in range(len(cs))]
    data=dict(stats=get("trial")["summary"],rows=rows,cases=cs,source=sources,models=MODELS,demo=demo(),rules=get("rules"))
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()

def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    with sync_playwright()as pw:
        edge=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=edge.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert not errors,errors
            p.screenshot(path=ROOT/"tmp"/("behavior-"+str(width)+".png"))
            seen=set()
            for group,results in get("trial")["summary"].items():
                p.locator(f'[data-g="{group}"]').click()
                for model in ("pool",*MODELS):
                    p.select_option("#model",model)
                    for j,arm in enumerate(ARMS):
                        s=results[model][arm];block=p.locator("#metrics article").nth(j)
                        assert block.locator(".big").text_content().startswith(f'{s["success"]} / {s["tasks"]}　')
                        cost=s["perSuccess"]["tokens"]
                        assert block.locator(".row b").nth(1).text_content()==("산출 불가"if cost is None else p.evaluate(
                            "n=>n.toLocaleString('ko-KR',{maximumFractionDigits:2})",cost))
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if model=="pool":continue
                    for i,c in enumerate(read(SUITE)["cases"]):
                        if c["group"]!=group:continue
                        p.select_option("#case",str(i))
                        assert p.locator("#ask").text_content()==c["request"]
                        assert p.locator("#one").input_value()==model
                        for j,arm in enumerate(ARMS):
                            r,=[x for x in rows if x["index"]==i and x["model"]==model and x["arm"]==arm]
                            content=p.locator("#decisions pre").nth(j).text_content()
                            assert all(t["reply"]["answer"]in content for t in r["turns"])
                            seen.add((i,model,arm))
            assert len(seen)==len(rows)
            for n,(a,b,c)in enumerate(demo()):
                p.locator("#people").fill(str(n))
                assert p.locator("#unit").text_content()==f"{b}원 (+{b-a}원)"
                assert p.locator("#fixed").text_content()==f"{c}원 (+{c-a}원)"
            assert not errors,errors
        edge.close()
    assert all(url.startswith("file:")for url in urls)
    return dict(widths=[360,1080],episodes=len(rows),tasks=13,examples=17,externalRequests=0,page=digest(PAGE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--build"in sys.argv:
        PAGE.write_bytes(render());print("PASS",digest(PAGE))
    else:
        data=screen();save("screen-final",data);print(data)
