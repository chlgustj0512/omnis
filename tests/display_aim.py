"""Read the interactive report back in Edge, offline and at two screen widths."""
from playwright.sync_api import sync_playwright
from display_side import EDGE
import sys
from page_aim import view,render,VIEW,OUT,read,digest,seal
from trial_aim import ROOT

def check():
    assert VIEW.read_bytes()==render()
    data=view()
    tmp=ROOT/"build/aim147";tmp.mkdir(exist_ok=True,parents=True)
    faults=[]
    counts=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:faults.append(str(e)))
        page.on("request",lambda r:None if r.url==VIEW.as_uri() else faults.append(r.url))
        page.goto(VIEW.as_uri())
        for width in (360,1120):
            page.set_viewport_size(dict(width=width,height=960))
            page.reload()
            page.screenshot(path=tmp/f"result{width}.png")
            page.locator("#cost summary").click()
            n=0
            for group,label in data["groups"].items():
                page.get_by_role("button",name=label,exact=True).click()
                assert page.locator("#groups button[aria-pressed=true]").inner_text()==label
                pair=data["summary"][group]
                assert page.locator(".big strong").all_text_contents()==[f"{x['n']} / {x['attempts']}"for x in pair.values()]
                for mode in ("each","total","loss"):
                    page.locator(f"#modes button[data-key={mode}]").click()
                    actual=page.locator("#costs tr").evaluate_all("rs=>rs.map(r=>[...r.cells].map(v=>v.textContent))")
                    for row,(k,key) in zip(actual,data["metrics"].items(),strict=True):
                        assert row[0]==key
                        for text,p in zip(row[1:],pair.values(),strict=True):
                            if mode=="each" and not p["n"]:
                                assert text=="산출 불가"
                                continue
                            raw=p["loss" if mode=="loss" else "total"][k]
                            value=raw/(p["n"] if mode=="each" else 1)/(1000 if k=="ms" else 1)
                            assert abs(float(text.replace(",",""))-value)<.00501
                checks=page.evaluate("""() => {
                    const out=[];
                    for(const opt of document.querySelectorAll('#which option')){
                        document.querySelector('#which').value=opt.value;
                        for(const choice of document.querySelectorAll('#seed option')){
                            const s=document.querySelector('#seed');
                            s.value=choice.value;s.dispatchEvent(new Event('change'));
                            document.querySelector('main>details:last-of-type').open=true;
                            for(const card of document.querySelectorAll('#result article')){
                                card.querySelector("details").open=true;
                                out.push({id:+opt.value,seed:+choice.value,arm:card.dataset.arm,
                                  steps:card.querySelectorAll('li').length,ok:!!card.querySelector('.ok'),
                                  user:document.querySelector('#request').textContent,
                                  record:JSON.parse(card.querySelector('pre').textContent),
                                  fits:document.documentElement.scrollWidth<=innerWidth});
                            }
                        }
                    }return out;
                }""")
                assigned={(r["case"],r["seed"],r["arm"]):r for r in data["sessions"] if r["group"]==group}
                for x in checks:
                    row=assigned.pop((x["id"],x["seed"],x["arm"]))
                    assert x["user"]==row["request"] and x["ok"]==row["ok"] and x["steps"]==len(row["history"])
                    assert x["record"]==dict(history=row["history"],verdict=row["verdict"])
                    assert x["fits"],(width,label,x["id"])
                    n+=1
                assert not assigned
            assert n==48
            counts.append(dict(width=width,sessions=n,costTables=9))
        browser.close()
    assert not faults,faults
    return dict(view=digest(VIEW),counts=counts,externalRequests=0,errors=0)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    file=OUT/"display.json"
    if "--record" in sys.argv:seal(file,result)
    assert read(file)==result
    print(result)
