"""Render only self-contained, replayed and checked observations."""
from package_actions import *
from trial_actions import BASE,LOG,SUITE,MODELS,ARMS,inspect_suite,report
from project_market import inputs as market
TEMPLATE=ROOT/"tests/actions_map.html"
CSS=ROOT/"tests/project_items_map.html"
def render():
    _,cases=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    trial=get("trial")
    assert trial==report(rows)
    examples=[]
    for operation,value,wanted in [("--set","4","4"),("--add","4","17"),("--add","-4","9")]:
        p=call(EXE,"preview-items",*market(),"--session",get("actions")["context"]["session"],operation,3,13,value,"--at",3)
        x,=p["changes"]
        assert x["new"]==wanted and x["old"]=="13" and x["alias"]=="판매"
        lines=steps()[:8]
        lines[5]=lines[5].replace("'--add'",repr(operation)).replace("'4'",repr(value))
        examples.append(dict(cmd=f"{operation} 3 13 {value} --at 3",steps=lines,**x))
    sources=[(BASE/str(i)/"program.omni").read_text("utf8")for i in range(len(cases))]
    refs=[contexts(inputs(BASE/str(i)))["rows"]for i in range(len(cases))]
    data=dict(cases=cases,summary=trial["summary"],rows=rows,examples=examples,sources=sources,refs=refs,
              bench={k:v["summary"]for k,v in get("bench")["cases"].items()})
    style=CSS.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",style).replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda error:errors.append(str(error)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert not errors,errors
            for i,n in enumerate(["4","17","9"]):
                p.locator("#example button").nth(i).click()
                assert p.locator("#number").text_content()=="13 → "+n+"개"
            p.locator("#example button").nth(1).click()
            seen=set()
            for group,results in get("trial")["summary"].items():
                p.locator(f'[data-k="{group}"]').click()
                for m in [*MODELS,"pool"]:
                    p.select_option("#model",m)
                    for j,k in enumerate(ARMS):
                        x=results[m][k]
                        assert p.locator(".metric").nth(j).text_content().startswith(f'{x["success"]} / {x["tasks"]}　')
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if m=="pool":continue
                    ok=0
                    for i,c in enumerate(read(SUITE)["cases"]):
                        if c["group"]!=group and not(c["group"]=="open"and c["intent"]==group):continue
                        p.select_option("#task",str(i))
                        assert p.locator("#question").text_content()==c["request"]
                        assert p.locator("#answers article").count()==2
                        ok+=p.locator("#answers .ok").count()
                        seen.add((m,i))
                    assert ok==sum(results[m][a]["success"]for a in ARMS)
            assert len(seen)==32
            p.locator('[data-k="open"]').click()
            p.select_option("#who",MODELS[0]);p.select_option("#task","6")
            p.locator("#answers summary").last.click()
            assert p.locator("#answers pre").last.is_visible()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#answers summary").last.click()
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"actions-{width}.png"),full_page=True)
        app.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls),(errors,urls)
    return dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(PAGE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    raw=render()
    if not PAGE.exists():PAGE.write_bytes(raw)
    assert PAGE.read_bytes()==raw
    if "--check"in sys.argv:save("screen",screen())
    print("PASS",len(raw))
