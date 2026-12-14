"""Embed only the recorded trial, checked sources and actually executed price examples."""
from package_literals import *
from check_literals import flags,run,publish
TEMPLATE=ROOT/"tests/literal_map.html"
CSS=ROOT/"tests/project_items_map.html"
def examples(w):
    data=get("proof")["demo"]
    original=w/"before.obc"
    args=flags(BOOK)
    checked(EXE,"build",args[0],original,*args[1:])
    images=[original]
    for i in (1,2):
        folder=w/str(i)
        plan=publish(args,["--session",data["context"]["session"],"--set",data["site"],3,6,"--at",i],folder)
        assert plan==data["plans"][i-1]["plan"]
        images.append(folder/"program.obc")
    result=[]
    for k,path in enumerate(images):
        values=deepcopy(DEMO["values"])
        if k:values[0][k]=6
        observed=[run("run",path,"앱::비교","--arg",n)for n in range(17)]
        assert observed==[observable(DEMO,values,n)for n in range(17)]
        result.append(observed)
    assert [r[8]for r in result]==[[27,27],[51,27],[30,27]]
    return dict(programs=list(map(digest,images)),values=result)
def render():
    _,cases=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    trial=get("trial")
    assert trial==report(rows)
    refs=[];sources=[]
    for i,c in enumerate(cases):
        p=BASE/str(i);src,lock,*libs=paths(p)
        app=ui.Review(src,lock,libs);app.inline=True
        sources.append("\n\n".join(a.name+"\n"+a.read_text("utf8")for a in (src,*[x.with_suffix(".omni")for x in libs])))
        full=app.list_rows()
        assert len(full)==6
        plain=[{k:v for k,v in x.items()if k!="식"}for x in full]
        for r in rows:
            if r["index"]==i:
                for t in r["turns"]:
                    if t["event"]=="목록확인":assert t["result"]==(full if r["arm"]=="inline"else plain)
                    if t["event"]=="원문조회"and "식"in t["result"]:
                        assert t["result"]["식"]=={x["target"]:x["식"]for x in full}
        refs.append(full)
    data=dict(cases=cases,summary=trial["summary"],rows=rows,inputs=list(map(probes,cases)),
              examples=get("examples")["values"],steps=steps(),sources=sources,refs=refs)
    style=CSS.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",style).replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[];rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda error:errors.append(str(error)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert not errors,errors
            assert p.locator("#people").input_value()=="8"
            for i,values in enumerate(get("examples")["values"]):
                p.locator("#example button").nth(i).click()
                for n,(a,b)in enumerate(values):
                    p.locator("#people").fill(str(n))
                    assert p.locator("#number").text_content()==str(n)+"명"
                    assert p.locator("#total").text_content()=="= "+str(a)
                    assert p.locator("#explain").text_content().startswith("연습용 "+str(b)+" 유지")
                assert p.locator("#points .current").bounding_box()["height"]>20
            p.locator("#people").fill("8")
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
                        if c["group"]!=group:continue
                        p.select_option("#task",str(i))
                        assert p.locator("#question").text_content()==c["request"]
                        assert p.locator("#answers article").count()==2
                        for k,article in enumerate(p.locator("#answers article").all()):
                            r,=[r for r in rows if r["model"]==m and r["index"]==i and r["arm"]==ARMS[k]]
                            assert article.locator("pre").count()==len(r["turns"])
                            if r["check"]["saved"]:
                                assert article.locator(".row").count()==len(probes(c))
                                assert all(x in article.text_content()for x in r["check"]["asyncResults"])
                        ok+=p.locator("#answers .ok").count()
                        seen.add((m,i))
                    assert ok==sum(results[m][a]["success"]for a in ARMS)
            assert len(seen)==32
            diff=[r for r in rows if r["arm"]=="lookup"and r["group"]=="open"and any(
                z["arm"]=="inline"and z["model"]==r["model"]and z["index"]==r["index"]and z["check"]["complete"]!=r["check"]["complete"] for z in rows)]
            for r in diff:
                p.locator("#twin").click()
                assert p.locator("#task").input_value()==str(r["index"])and p.locator("#who").input_value()==r["model"]
                assert p.locator("#answers .ok").count()==1
            p.locator('[data-k="open"]').click()
            p.locator("#answers summary").last.click()
            assert p.locator("#answers pre").last.is_visible()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#answers summary").last.click()
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"literals-{width}.png"),full_page=True)
        app.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls),(errors,urls)
    return dict(widths=[360,1080],episodes=64,tasks=16,examples=51,externalRequests=0,page=digest(PAGE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--examples"in sys.argv:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:save("examples",examples(Path(d)))
        print("PASS 51")
    else:
        raw=render()
        if not PAGE.exists():PAGE.write_bytes(raw)
        assert PAGE.read_bytes()==raw
        if "--check"in sys.argv:save("screen",screen())
        print("PASS",len(raw))
