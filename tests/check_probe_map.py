"""Build an entirely offline explorer from real native previews and saved responses."""
from package_probes import *
from check_probes import proposal,catalog,edit,probe,lit
from check_literal_map import CSS
TEMPLATE=ROOT/"tests/probe_map.html"
def scores():
    cfg=lit.flags(GAME)
    ctx=catalog(cfg)
    trials=[]
    for site,index in [(2,1),(2,2),(5,2)]:
        ops=edit(ctx,site,5,9,index)
        tests=[]
        for n in range(9):
            tests+=probe("판::표시","참",n,100,rule="성공(확인(있음(129)))" if n==4 else None)
            tests+=probe("판::연습",n,100,rule="keep" if n==4 else None)
        out=proposal(cfg,ops,tests)
        assert out["checksPassed"]==(site==index==2)
        values=[]
        for n in range(9):
            original=100+5*n+5*(n>=4)
            candidate=original+(4*n if index==1 else 4)*(n>=4)
            a,b=out["probes"][n*2:n*2+2]
            assert a["before"]==f"성공(확인(있음({original})))"and b["before"]==str(original)
            assert a["after"]==f"성공(확인(있음({candidate if site==2 else original})))"
            assert b["after"]==str(original if site==2 else candidate)
            values.append([original,int(a["after"].split("(")[3].split(")")[0]),original,int(b["after"])])
        trials.append(dict(receipt=out,results=values))
    return trials

def render():
    _,cs=inspect_suite()
    r=get("trial");audit=get("audit")
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert r==report(rows)and digest(LOG)==audit["raw"]
    assert all((a["case"],a["model"],a["arm"])==(b["index"]+1,b["model"],b["arm"])for a,b in zip(audit["rows"],rows,strict=True))
    sources=["\n\n".join(p.name+"\n"+p.read_text("utf8")for p in sorted((BASE/str(i)).glob("*.omni")))for i in range(len(cs))]
    data=dict(stats=r["summary"],rows=rows,audit=audit,cases=cs,points=list(map(probes,cs)),source=sources,
              game=[{"pass":p["receipt"]["checksPassed"],"results":p["results"]}for p in get("scores")],
              steps=steps(),states=get("proof")["game"]["plan"]["probes"][1:4],guard=get("guard")["replay"]["altered"])
    style=CSS.read_text("utf8").split("<style>")[1].split("</style>")[0]
    return TEMPLATE.read_text("utf8").replace("__STYLE__",style).replace("__DATA__",wire(data).replace("<",r"\u003c")).encode()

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
            assert p.locator("#judge").text_content()=="검산 통과"
            assert p.locator("#cmd").text_content()=="\n".join(steps())
            for j,s in enumerate(get("scores")):
                p.locator("#pick button").nth(j).click()
                assert p.locator("#judge").text_content()==("검산 통과" if j==1 else "저장 거절")
                for n,(a,b,c,d)in enumerate(s["results"]):
                    p.locator("#bars button").nth(n).click()
                    assert p.locator("#counts b").all_text_contents()==[f"{a} → {b}점",f"{c} → {d}점"]
            seen=set()
            for group,results in get("trial")["summary"].items():
                p.locator(f'[data-k="{group}"]').click()
                for model in (*MODELS,"pool"):
                    p.select_option("#model",model)
                    for j,arm in enumerate(ARMS):
                        s=results[model][arm];block=p.locator("#metrics article").nth(j)
                        assert block.locator(".metric").text_content().startswith(f'{s["success"]} / {s["tasks"]}　')
                        cost=s["perSuccess"]["tokens"]
                        assert block.locator(".row b").nth(4).text_content()==("산출 불가"if cost is None else f"{cost:,.2f}".rstrip("0").rstrip("."))
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    if model=="pool":continue
                    for i,c in enumerate(read(SUITE)["cases"]):
                        if c["group"]!=group:continue
                        p.select_option("#task",str(i))
                        assert p.locator("#question").text_content()==c["request"]
                        for j,arm in enumerate(ARMS):
                            r,=[r for r in rows if (r["model"],r["arm"],r["index"])==(model,arm,i)]
                            article=p.locator("#answers article").nth(j)
                            assert article.locator("pre").count()==len(r["turns"])
                            assert article.locator(".ok").count()==int(success(r))
                            if r["check"]["saved"]:assert article.locator(".row").count()==len(probes(c))
                            seen.add((model,arm,i))
            assert len(seen)==60
            p.reload()
            p.locator("#answers article").last.locator("summary").first.click()
            assert p.locator("#answers pre").last.is_visible()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#answers article").last.locator("summary").first.click()
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"probes-{width}.png"),full_page=True)
        edge.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls)
    return dict(widths=[360,1080],episodes=60,tasks=10,examples=27,externalRequests=0,page=digest(PAGE))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    save("scores",scores())
    raw=render()
    if not PAGE.exists():PAGE.write_bytes(raw)
    assert PAGE.read_bytes()==raw
    if "--check"in sys.argv:save("screen",screen())
    print("PASS",len(raw))
