"""Exercise the offline filters, exact result mapping, local imports and failure state."""
from copy import deepcopy
from itertools import product
import sys,json
from playwright.sync_api import sync_playwright
from display_side import EDGE
from kit_echo import VIEW,DATA,render,OUT,digest,read,ROOT,seal

def check(screens=False):
    assert render()==VIEW.read_bytes()
    fault=[]
    presets=read(DATA)
    original=presets["exhibit"]["doc"]
    checks=[]
    for loads in [False,True]:
        for flags in product(range(3),repeat=6):
            need={k for k,rule in enumerate(flags,1) if rule==1}
            avoid={k for k,rule in enumerate(flags,1) if rule==2}
            wanted=[]
            for item in original["trace"]["statements"]:
                hit={k for k,n,q in item["visits"] if not loads or q>0}
                if need<=hit and not avoid&hit:wanted.append(item["path"])
            checks.append((flags,loads,wanted))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda error:fault.append(str(error)))
        tab.on("request",lambda req:None if req.url.startswith("file:") else fault.append(req.url))
        tab.goto(VIEW.as_uri())
        def width_ok():
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        for width in (360,1120):
            tab.set_viewport_size(dict(width=width,height=1080))
            tab.reload()
            assert tab.locator(".entry").count()==2
            if screens:tab.screenshot(path=ROOT/f"build/trace145a/input{width}.png")
            width_ok()
            tab.locator("#loads").check()
            assert tab.locator(".entry").count()==1 and "특별::기본요금" in tab.locator(".entry").inner_text()
            tab.locator(".entry summary").click()
            assert tab.locator(".entry details").is_visible()
            assert original["trace"]["statements"][0]["id"] in tab.locator(".entry details").inner_text()
            width_ok()
            tab.locator("#clear").click()
            assert tab.locator(".entry").count()==8
            tab.locator("#cases select").nth(0).select_option("1")
            assert tab.locator(".entry").count()==2
            tab.locator("#state").click()
            assert tab.locator(".entry").count()==1 and "미확인" in tab.locator(".entry").inner_text()
            width_ok()
            tab.select_option("#lang","en")
            assert "unknown_value" in tab.locator(".entry").inner_text()
            tab.select_option("#lang","both")
            assert tab.locator(".code").inner_text() in presets["state"]["lines"]["both"].values()
            width_ok()
            tab.locator("#next").click()
            assert tab.locator("#cases select").count()==2 and tab.locator(".entry").count()==1
            tab.locator("#clear").click()
            tab.locator("#forward").click()
            assert tab.locator(".entry").count()==2
            tab.locator("#back").click()
            assert tab.locator(".entry").count()==8
            tab.locator("#reset").click()
            assert tab.locator(".entry").count()==1
            width_ok()
            def upload(doc):
                tab.locator("#file").set_input_files(dict(name="원문 기록.json",mimeType="application/json",buffer=json.dumps(doc).encode()))
            upload(original)
            tab.wait_for_function("document.querySelector('#intro').textContent.includes('원문 기록.json')")
            assert tab.locator(".entry").count()==8 and tab.locator(".code").count()==0
            for bad in ["sha","entry","duplicate","order","count","case","code","unknown","empty"]:
                v=deepcopy(original);t=v["trace"];s=t["statements"][0];first=s["visits"][0]
                if bad=="sha":v["revision"]="bad"
                if bad=="entry":v["results"][2]["id"]=v["results"][1]["id"]
                if bad=="duplicate":t["statements"].append(s)
                if bad=="order":s["visits"].reverse()
                if bad=="count":first[2]=first[1]+1
                if bad=="case":first[0]=0
                if bad=="code":s["functionId"]="invalid"
                if bad=="unknown":t["format"]="2"
                if bad=="empty":s["visits"]=[]
                tab.evaluate("document.querySelector('#err').textContent=''")
                upload(v)
                tab.wait_for_function("document.querySelector('#err').textContent.length>0")
                assert tab.locator(".entry").count()==8
            width_ok()
            tab.locator("#exhibit").click()
        # Check all 729 combinations against independently derived path sets, in both modes.
        diff=tab.evaluate("""items=>{
          for(const [f,l,wanted] of items){
            flags=f;document.querySelector('#loads').checked=l;draw();
            const paths=Array.from(document.querySelectorAll('.addr'),x=>x.textContent);
            if(JSON.stringify(paths)!==JSON.stringify(wanted))return [f,l,paths,wanted]
          }
          return null
        }""",checks)
        assert diff is None,diff
        browser.close()
    assert not fault,fault
    return dict(view=digest(VIEW),widths=[360,1120],combinations=len(checks),invalidPerWidth=9,external=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check("--screens" in sys.argv)
    f=OUT/"viewer.json"
    if "--record" in sys.argv and not f.exists():seal(f,doc)
    assert read(f)==doc
    print("PASS",doc)
