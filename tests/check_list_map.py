from package_list_edit import *
from trial_list_edit import collect
from operand_lookup import wire
TEMPLATE=ROOT/"tests/list_edit_map.html"
def data():
    rev,uid=ids()
    plans=[]
    for i in range(4):
        fail={0:"E_MULTIPLE",2:"E_PRIOR"}.get(i)
        args=["--at",str(i)] if i else []
        r=checked(EXE,"preview-item",FIX,rev,uid,"13","808",*args,fail=fail)
        plans.append(dict(code=fail)if fail else json.loads(r.stdout))
    score=get("comparison")
    assert score["trials"]["both"]["correct"]==19 and score["trials"]["both"]["wrongProposals"]==4
    rows=[]
    for q,r in zip(collect(),score["fresh"],strict=True):
        assert all(q[k]==r[k]for k in ("index","model","seed","choice"))
        rows.append(dict(i=r["index"],name=r["model"],seed=r["seed"],text=q["attempts"][-1]["reply"]["answer"],
                ok=r["correct"],wrong=r["wrongProposal"],code=r["receipt"]["status"],n=r["attempts"]))
    def metrics(v):
        return {k:[v["visible"][k]["perCorrect"],v["includingSubprocess"][k]["perCorrect"]]for k in v["visible"]}
    summary={k:metrics(v)for k,v in score["comparison"].items()}
    sizes={label:{k:metrics(v[label])for k,v in score["sizes"].items()}for label in ("소량","재고","장부")}
    cmd="\n".join(steps()[:2]+["./omnis.exe preview-item 소량.ons $base $item 13 808"])
    return dict(cmd=cmd,plans=plans,jobs=get("tasks"),rows=rows,summary=summary,sizes=sizes)
def render():
    return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data()).replace("<",r"\u003c")).encode()
def screen():
    from playwright.sync_api import sync_playwright
    errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda error:errors.append(str(error)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=900));p.goto(PAGE.as_uri())
            assert p.locator("#status").text_content()=="E_MULTIPLE"
            for i,expected in [(1,"80881413"),(2,"1381413"),(3,"13814808")]:
                p.locator("#choices button").nth(i).click()
                assert p.locator("#cells").text_content()==expected
            p.locator("summary").click()
            assert p.locator("#cmd").text_content().endswith("--at 3")
            p.locator("summary").click()
            wrong=0
            for i in range(12):
                p.select_option("#task",str(i))
                assert p.locator("article").count()==4
                wrong+=p.locator("article.bad").count()
            assert wrong==4
            for i in range(3):
                p.locator("#tokens button").nth(i).click()
                for k in ("소량","재고","장부",""):
                    p.select_option("#size",k)
                    assert p.locator("#results tr").count()==5
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#tokens button").first.click()
            assert p.locator("tr.em td").last.text_content()=="686.62"
            p.select_option("#task","10")
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=str(ROOT/"tmp"/f"list-edit-{width}.png"),full_page=True)
        app.close()
    assert not errors and urls and all(u==PAGE.as_uri()for u in urls),(errors,urls)
    return dict(widths=[360,1080],tasks=48,wrong=4,positions=4,transports=12,page=digest(PAGE),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    raw=render()
    if not PAGE.exists():PAGE.write_bytes(raw)
    assert PAGE.read_bytes()==raw
    if "--check"in sys.argv:save("screen",screen())
    print("PASS",len(raw))
