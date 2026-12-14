from trial_layout import MODELS,SEEDS,CASES,OUT,ROOT,save,get,view,sys,digest,wire
from layout_expected import GOLD
from itertools import product

PAGE=OUT/"OMNIS_AI함수찾기.html"
TEMPLATE=ROOT/"tests/lookup_map.html"
def payload():
    def name(i,key):
        if key is None:return "보류"
        node,=[f for f in view(CASES[i][0]).read(view(CASES[i][0]).key)["functions"]if f.get("id")==key]
        return " · ".join(str(x)for x in [node.get("module"),node["function"],"포함"if node.get("slot")else"제외"]if x)
    arms=[]
    for mode,file in (("menu","discovery"),("name","discovery"),("groups","grouped")):
        result=get(file);rows=[]
        for r in result["trials"]:
            if r["arm"]!=mode:continue
            i=r["index"];status=r["outcome"];reply=r["reply"]
            rows.append(dict(i=i,m=MODELS.index(r["model"]),s=r["seed"],chosen=name(i,r["selected"]),
                        ok=status in ("hold","found"),result=dict(hold="정답",found="정답",wrong="잘못 선택",missed="놓침")[status],
                        input=reply["input"],output=reply["output"],raw=reply["answer"]))
        assert len(rows)==48
        arms.append(dict(rows=rows,stats=result["summary"][mode]["both"]))
    return dict(questions=CASES,gold=[name(i,g)for i,g in enumerate(GOLD)],arms=arms)

def render():
    return TEMPLATE.read_text("utf8").replace("__LOOKUP__",wire(payload()).replace("<",r"\u003c")).encode()

def check():
    from playwright.sync_api import sync_playwright
    data=payload()
    assert PAGE.read_bytes()==render()
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True);errors=[];urls=[]
        p.on("pageerror",lambda e:errors.append(str(e)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1120):
            p.set_viewport_size(dict(width=width,height=1050));p.goto(PAGE.as_uri())
            p.screenshot(path=str(ROOT/f"tmp/lookup-{width}.png"),full_page=True)
            for i,m,s in product(range(12),range(2),SEEDS):
                state=p.evaluate("""([i,m,s])=>{
                  for (const [id,x] of [['q',i],['model',m],['seed',s]]){
                    const a=document.getElementById(id);a.value=x;a.dispatchEvent(new Event('change'));
                  }
                  document.querySelectorAll('details').forEach(x=>x.open=true);
                  return [document.getElementById('answer').textContent,
                     ...[...document.querySelectorAll('article')].map(x=>[x.querySelector('.box').textContent,x.querySelector('code').textContent]),
                     document.documentElement.scrollWidth<=innerWidth]
                }""",[i,m,s])
                expected=["정답　"+data["gold"][i]]
                for arm in data["arms"]:
                    r,=[x for x in arm["rows"]if (x["i"],x["m"],x["s"])==(i,m,s)]
                    expected.append([r["chosen"]+" · "+r["result"],r["raw"]])
                assert state==expected+[True],(i,m,s,state)
            for scope,divisor,unit in product(["cold","warm"],["perFound","perCorrect"],["o200k_base","cl100k_base","qwen"]):
                for key,val in [("scope",scope),("divisor",divisor),("unit",unit)]:p.locator("#"+key).select_option(value=val)
                assert p.locator("#bars strong").all_text_contents()==[
                        f'{arm["stats"][scope][unit][divisor]:,.2f} 토큰'for arm in data["arms"]]
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(url.startswith("file:")for url in urls),(errors,urls)
    return dict(widths=[360,1120],answersPerWidth=144,totalsPerWidth=36,externalRequests=0,page=digest(PAGE))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        r=check()
        if "--record"in sys.argv:save("lookup-screen",r)
        print(r)
