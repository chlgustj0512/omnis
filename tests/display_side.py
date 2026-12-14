"""Offline, keyboard and mobile paths for the reusable result viewer."""
from copy import deepcopy
import json,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from kit_side import OUT,ROOT,read,digest,seal,SAMPLES,VIEW,render
EDGE="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"

def check(screenshots=False):
    assert VIEW.read_bytes()==render()
    samples=read(SAMPLES)
    faults=[]
    checked=0
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path=EDGE,headless=True,chromium_sandbox=True)
        tab=browser.new_page(offline=True)
        tab.on("pageerror",lambda err:faults.append(str(err)))
        tab.on("request",lambda req:None if req.url.startswith("file:") else faults.append(req.url))
        tab.goto(VIEW.as_uri())
        for width in (360,1120):
            tab.set_viewport_size(dict(width=width,height=900))
            tab.reload()
            assert "0명" in tab.locator("#note").inner_text()
            if screenshots:tab.screenshot(path=ROOT/"build/sidework"/f"demo{width}.png",full_page=True)
            for name,doc in samples.items():
                tab.locator(f'button[value="{name}"]').press("Enter")
                assert doc["main"] in tab.locator("#summary").inner_text()
                for mode,n in (("all",6),("diff",doc["report"]["changedCases"]),("bad",len(doc["misses"]))):
                    tab.select_option("#filter",mode)
                    assert tab.locator("tbody tr").count()==n
                    assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    checked+=1
                tab.locator("article summary").first.click()
                assert doc["report"]["groups"][0]["id"] in tab.locator("article").first.inner_text()
            def load(doc):
                tab.set_input_files("#file",dict(name="검토.json",mimeType="application/json",buffer=json.dumps(doc).encode()))
            sample=deepcopy(samples["기획"]["report"])
            sample["results"][0]["before"]="<i>문자 그대로</i>"
            load(sample)
            tab.wait_for_function("document.getElementById('eyebrow').textContent.includes('검토.json')")
            assert tab.locator("tbody tr").count()==6
            assert tab.locator('td i').count()==0 and "<i>문자 그대로</i>" in tab.locator("#cards").inner_text()
            assert tab.locator("tbody tr.miss").count()==0
            assert tab.locator('#filter option[value="bad"]').is_hidden()
            for bad in ("twice","group","hash","flag","count","empty","first"):
                row=deepcopy(sample)
                if bad=="twice":row["groups"][1]["cases"][0]=1
                if bad=="group":row["groups"][0]["id"]=row["groups"][1]["id"]
                if bad=="hash":row["results"][0]["beforeState"]="x"
                if bad=="flag":row["results"][0]["changed"]=True
                if bad=="count":row["changedEntries"]+=1
                if bad=="empty":row["groups"]=[]
                if bad=="first":row["groups"][1]["firstChangedCase"]=2
                load(row)
                tab.wait_for_function("document.getElementById('error').textContent.length>0")
                assert "검토.json" in tab.locator("#eyebrow").inner_text()
                assert "<i>문자 그대로</i>" in tab.locator("#cards").inner_text()
                tab.evaluate("document.getElementById('error').textContent=''")
            tab.locator('button[value="빈자리"]').click()
            assert tab.locator("tbody tr.miss").count()==1
        browser.close()
    assert not faults,faults
    return dict(view=digest(VIEW),widths=[360,1120],filters=checked,malformedPerWidth=7,localOnly=True)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    proof=check("--screens" in sys.argv)
    if "--record" in sys.argv:seal(OUT/"viewer.json",proof)
    assert proof==read(OUT/"viewer.json")
    print(proof)
