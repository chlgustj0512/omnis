from test_signatures import ROOT,OUT,save,get,digest,sys,json
from trial_signatures import MODELS,SEEDS
from unittest.mock import patch
import check_type_map as base
PAGE=OUT/"OMNIS_함수와검색.html"
TEMPLATE=ROOT/"tests/signature_map.html"
def file_info(k,name,first):
    with patch.object(base,"get",get):r=base.file_info(k,name,first)
    r["functions"]=get("functions")["tables"][k]["rows"]
    return r
describe=base.describe
def data():
    files=[file_info(*k)for k in [("examples/tasks/게임입력전달.omni","게임 입력",7),("linked","경기와 훈련",6),
            ("bits","별 나누기",7),("list","목록 한 칸",7),("examples/collections/세칸배열.omni","세 칸 배열",6)]]
    rows=[];totals={}
    for tag in ("ai",):
        r=get(tag);totals.update(r["summary"])
        for v in r["rows"]:
            rows.append(dict(**{k:v[k]for k in ("index","arm","model","seed","outcome","returned","modelTokens")},
                answers=[t["reply"]["answer"]for t in v["attempts"]],readable=describe(v["choice"])))
    cases=[]
    for _,q,t,x,a,out in get("frozen")["questions"]:
        meaning=("명령 "+str(out)+"번"if type(out)is int else "여러 곳에 있음"if out=="E_MULTIPLE"else"일치하는 곳이 없음")
        cases.append(dict(q=q,gold=describe([t,x,a])+" · "+meaning))
    return dict(files=files,cases=cases,models=dict(zip(MODELS,["Qwen 2.5 Coder 7B","Llama 3.1 8B"])),seeds=SEEDS,rows=rows,totals=totals,compare=r["costs"]["signatures"])
def render():return TEMPLATE.read_text("utf8").replace("__DATA__",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    model=data();errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda x:errors.append(str(x)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=920));p.goto(PAGE.as_uri())
            p.locator("#ports button").first.click()
            for k in ("7","6","8"):
                p.locator("#edges button").first.click();assert p.locator("#kind").input_value()==k
            assert p.locator("#kind").input_value()=="8"and p.locator("#title").text_content()=="16비트 부호 있는 정수"
            p.locator("#crumb button").first.click();assert p.locator("#kind").input_value()=="11"
            p.locator("#types details summary").nth(1).click()
            for i,f in enumerate(model["files"]):
                p.locator("#file").select_option(str(i))
                for j,fn in enumerate(f["functions"]):
                    p.locator("#fn").select_option(str(j))
                    assert json.loads(p.locator("#fnraw").text_content())==fn
                    for n,t in enumerate([*fn["inputs"],fn["result"]]):
                        p.locator("#ports button").nth(n).click()
                        assert p.locator("#kind").input_value()==str(t)
                        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                for k,item in f["rows"].items():
                    p.locator("#kind").select_option(str(k))
                    assert json.loads(p.locator("#raw").text_content())==item["raw"]
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if width==1080:
                p.reload();p.screenshot(path=str(ROOT/"tmp/signature-view.png"),full_page=True)
            p.locator("#b").click();p.locator("#ai summary").nth(1).click()
            for name in ("both",*MODELS):
                p.locator("#model").select_option(name)
                for unit in ("model","o200k_base","cl100k_base","qwen"):
                    p.locator("#measure").select_option(unit)
                    for idx,d in enumerate(model["totals"].values()):
                        r=d[name]
                        card=p.locator(".box").nth(idx)
                        assert card.locator(".score").text_content()==f'{r["correct"]} / {r["tasks"]}'
                        cost=r["modelTokens"]if unit=="model"else r["transport"][unit]
                        val=card.locator("b").text_content()
                        if cost["perCorrect"] is None:assert val=="계산 불가"
                        else:assert float(val.split()[0].replace(",",""))==cost["perCorrect"]
            p.locator("#model").select_option("both")
            # Traverse all combinations on the local page without waiting for a frame between fields.
            observed=p.evaluate("""()=>{const rows=[];for(const item of data.rows){
              el("case").value=item.index;el("arm").value=item.arm;el("round").value=JSON.stringify([item.model,item.seed]);
              el("round").dispatchEvent(new Event("change"));
              rows.push([JSON.parse(el("reply").textContent),document.documentElement.scrollWidth<=innerWidth])}
              return rows}""")
            assert observed==[[dict(모델답=r["answers"],결과=r["returned"]),True]for r in model["rows"]]
            if width==1080:p.locator("#ai summary").nth(1).click();p.evaluate("window.scrollTo(0,0)");p.screenshot(path=str(ROOT/"tmp/signature-ai.png"),full_page=True)
            p.locator("#mistake").click()
            assert "다른 위치" in p.locator("#verdict").text_content() and "0b00011" in p.locator("#reply").text_content()
            assert "0b11" in p.locator("#answer").text_content()
            p.locator("#a").click();assert p.locator("#types").is_visible()
        app.close()
    assert not errors and all(u.startswith("file:")for u in urls)
    return dict(page=digest(PAGE),widths=[360,1080],files=len(model["files"]),views=sum(len(f["rows"])for f in model["files"]),functions=sum(len(f["functions"])for f in model["files"]),tasks=len(model["rows"]),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        r=check()
        if "--record"in sys.argv:save("screen",r)
        print(r)
