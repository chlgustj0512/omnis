"""Inspect both widths and every pair of alternatives, with and without the selected inputs."""
from playwright.sync_api import sync_playwright
from display_side import EDGE
from kit_route import VIEW,ITEMS,ROOT,OUT,digest,read,render,seal
import sys

def check():
    assert VIEW.read_bytes()==render()
    faults=[]
    temp=ROOT/"build/route146"
    temp.mkdir(exist_ok=True,parents=True)
    counts=[]
    with sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda err:faults.append(str(err)))
        page.on("request",lambda req:None if req.url==VIEW.as_uri() else faults.append(req.url))
        page.goto(VIEW.as_uri())
        for width in (360,1120):
            page.set_viewport_size(dict(width=width,height=980))
            for group,content in read(ITEMS).items():
                page.get_by_role("button",name=group,exact=True).click()
                assert page.locator('#tabs button[aria-pressed=true]').inner_text()==group
                if group=="요금":
                    page.screenshot(path=temp/f"demo{width}.png")
                checks=page.evaluate("""() => {
                    const seen=[];
                    for(let a=0;a<el('a').length;a++)for(let b=0;b<el('b').length;b++)for(const flag of [true,false]){
                        el('a').value=a;el('b').value=b;el('short').checked=flag;
                        el('b').dispatchEvent(new Event('change'));
                        const proof=JSON.parse(el('proof').textContent);
                        const rows=[...el('body').children].map(tr=>[tr.dataset.diff,...[...tr.children].slice(1).map(td=>td.textContent)]);
                        seen.push({a,b,flag,rows,ids:[proof.A.column,proof.B.column],fits:document.documentElement.scrollWidth<=innerWidth});
                    }
                    return seen;
                }""")
                data=content["report"]
                assert len(checks)==2*len(data["columns"])**2
                for c in checks:
                    a,b=c["a"],c["b"]
                    assert c["ids"]==[a,b] and c["fits"],(width,group,a,b)
                    assert c["rows"]==[[str(r["states"][a]!=r["states"][b]).lower(),*[r["outputs"][i]for i in (0,a,b)]]
                        for r in data["rows"] if not c["flag"] or r["case"] in data["witnesses"]]
                counts.append(len(checks))
                page.locator("summary").first.click()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.locator("summary").first.click()
        browser.close()
    assert not faults,faults
    return dict(view=digest(VIEW),widths=[360,1120],combos=sum(counts),external=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    p=OUT/"display.json"
    if "--record" in sys.argv and not p.exists():seal(p,doc)
    assert read(p)==doc
    print("PASS",doc)
