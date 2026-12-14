"""Inspect all assigned pairs and all cost panels in Edge without network access."""
import json,sys
from playwright.sync_api import sync_playwright
from display_side import EDGE
from report_where import VIEW,OUT,check,take,digest,read,seal
from trial_where import ROOT

def inspect():
    data=check()
    failures=[]
    temp=ROOT/"build/where148";temp.mkdir(parents=True,exist_ok=True)
    results=[]
    with sync_playwright() as pw:
        driver=pw.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        for width in (360,1120):
            page=driver.new_page(offline=True,viewport=dict(width=width,height=1000))
            page.on("pageerror",lambda e:failures.append(str(e)))
            page.on("request",lambda r:None if r.url==VIEW.as_uri() else failures.append(r.url))
            page.goto(VIEW.as_uri())
            page.screenshot(path=temp/f"summary-{width}.png")
            page.locator("#cost summary").click()
            n=tables=0
            for group,name in data["groups"].items():
                page.get_by_role("button",name=name,exact=True).click()
                assert page.locator("#tabs [aria-pressed=true]").inner_text()==name
                pair=[a["scores"] for a in data["summary"][group].values()]
                assert page.locator(".rate").all_text_contents()==[f"{p['done']} / {p['count']}" for p in pair]
                for mode in ("each","totals","failed"):
                    page.locator(f"#modes button[data-key={mode}]").click()
                    values=page.locator("#amounts tr").evaluate_all("rs=>rs.map(r=>[...r.cells].map(v=>v.textContent))")
                    for row,(k,label) in zip(values,data["cost"].items(),strict=True):
                        assert row[0]==label
                        for text,p in zip(row[1:],pair,strict=True):
                            value=take(p,k,mode)
                            if value is None:assert text=="산출 불가"
                            else:assert abs(float(text.replace(",",""))-value)<.00501
                    tables+=1
                paths=page.evaluate("""() => {
                  const items=[];
                  for(const item of document.querySelectorAll('#request option')){
                    document.querySelector('#request').value=item.value;
                    for(const seed of document.querySelectorAll('#seed option')){
                      const s=document.querySelector('#seed');s.value=seed.value;s.dispatchEvent(new Event('change'));
                      for(const box of document.querySelectorAll('#story article')){
                        box.querySelector('details').open=true;
                        items.push([+item.value,+seed.value,box.querySelector('h3').textContent,
                          document.querySelector('#quote').textContent,!!box.querySelector('.ok'),
                          box.querySelectorAll('li').length,JSON.parse(box.querySelector('pre').textContent),
                          document.documentElement.scrollWidth<=innerWidth]);
                      }
                    }
                  }
                  return items;
                }""")
                todo={(r["case"],r["seed"],data["arms"][r["arm"]]):r for r in data["records"]if r["group"]==group}
                for i,seed,arm,q,ok,length,steps,fits in paths:
                    r=todo.pop((i,seed,arm))
                    assert q==r["request"] and ok==r["ok"] and steps==r["steps"] and length==len(steps)
                    assert fits,(width,i,seed,arm)
                    n+=1
                assert not todo
            assert n==48 and tables==9
            results.append(dict(width=width,sessions=n,costTables=tables))
            page.close()
        driver.close()
    assert not failures,failures
    return dict(view=digest(VIEW),counts=results,externalRequests=0,errors=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=inspect()
    path=OUT/"display.json"
    if "--record" in sys.argv:seal(path,doc)
    assert read(path)==doc
    print(doc)
