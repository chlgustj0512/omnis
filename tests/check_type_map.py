from test_type_table import ROOT,OUT,save,get,digest,sys,json
from typed_gold import GOLD
from trial_type_table import CASES,MODELS,SEEDS
PAGE=OUT/"OMNIS_자료형과검색.html"
TEMPLATE=ROOT/"tests/type_table_map.html"
LABELS=["정수","분수","판정","글자","논리"]
FAMILY={"array":"고정 배열","list":"목록","result":"결과","task":"작업","task_reason":"작업 사유",
        "task.start_error":"시작 오류","task.stop_reason":"중단 사유","option":"선택",
        "channel.send_end":"송신 끝","channel.receive_end":"수신 끝","channel.error":"전달 오류"}
def file_info(k,name,first):
    t=get("tables")["tables"][k]
    rows={}
    for j,label in enumerate(LABELS,1):
        rows[j]=dict(label=label,raw=dict(type=j,builtin=t["builtins"][j-1]),links=[],
            explain=["소수 부분이 없는 수입니다.","정확한 비율을 나타냅니다.","참과 거짓을 구별합니다.",
            "문자열을 나타냅니다.","참, 거짓, 모름을 구별합니다. 모름은 목록에서 값이 빠진 상태와 구별됩니다."][j-1],
            detail="기본 자료형 다섯 개는 실행기에 정의되어 있어 이 표에 별도 행을 저장하지 않습니다.")
    for r in t["rows"]:
        kind=r["family"];label=FAMILY.get(kind,kind)
        links=[];text="이 자료형에서 참조하는 다른 자료형을 확인할 수 있습니다."
        if kind=="record":
            label=(r["module"]+" · "if "module"in r else"")+r["name"]
            text="여러 값을 이름이 있는 칸으로 묶습니다. 아래에서 칸을 골라 보세요."
            links=r["fields"]
        elif kind=="machine":
            label=str(r["width"])+"비트 "+("비트열" if "signed"not in r else"부호 있는 정수"if r["signed"]else"부호 없는 정수")
            text="앞자리 0도 보존합니다."if "signed"not in r else"음수와 0, 양수를 담을 수 있습니다."if r["signed"]else"0과 양수를 담을 수 있습니다."
        else:
            if kind=="array":text=f'항상 {r["length"]}칸이며 각 칸의 자료형이 같습니다.'
            elif kind=="option":text="값이 있는 경우와 없는 경우를 구분합니다. 게임 입력에서 압력 정보가 빠질 수 있습니다."
            elif kind=="result":text="계산에 성공할 때와 실패할 때 전달할 값을 구별합니다."
            elif "first"not in r:text="다른 자료형을 참조하지 않습니다."
            if "first"in r:links.append(["성공"if kind in ("task","result")else"값",r["first"]])
            if "second"in r:links.append(["실패"if kind in ("task","result")else"사유",r["second"]])
        rows[r["type"]]=dict(label=label,raw=r,links=links,explain=text,
            detail=f'이 파일의 자료형 표는 {t["bytes"]:,}바이트입니다. 선택한 행은 표 시작점에서 {r["offset"]}바이트 떨어져 있고 길이는 {r["bytes"]}바이트입니다.')
    return dict(name=name,first=first,rows=rows)
def describe(q):
    if q is None:return "형식 또는 자료형 검사에서 보류됐습니다."
    t,x,a=q
    return f'‘{x}’ · 결과 {t}번 · 입력 '+(", ".join(str(n)+"번"for n in a)if a else"없음")
def data():
    files=[file_info(*k)for k in [("examples/tasks/게임입력전달.omni","게임 입력",7),("linked","경기와 훈련",6),
            ("bits","별 나누기",7),("list","목록 한 칸",7),("examples/collections/세칸배열.omni","세 칸 배열",6)]]
    rows=[];totals={}
    for tag in ("ai","shapes"):
        r=get(tag);totals.update(r["summary"])
        for v in r["rows"]:
            rows.append(dict(**{k:v[k]for k in ("index","arm","model","seed","outcome","returned","modelTokens")},
                answers=[t["reply"]["answer"]for t in v["attempts"]],readable=describe(v["choice"])))
    cases=[]
    for (_,q),(t,x,a,out) in zip(CASES,GOLD,strict=True):
        meaning=("명령 "+str(out)+"번"if type(out)is int else "여러 곳에 있음"if out=="E_MULTIPLE"else"일치하는 곳이 없음")
        cases.append(dict(q=q,gold=describe([t,x,a])+" · "+meaning))
    return dict(files=files,cases=cases,models=dict(zip(MODELS,["Qwen 2.5 Coder 7B","Llama 3.1 8B"])),seeds=SEEDS,rows=rows,totals=totals)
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
            p.locator("#edges button").first.click();p.locator("#edges button").first.click()
            assert p.locator("#kind").input_value()=="8"and p.locator("#title").text_content()=="16비트 부호 있는 정수"
            p.locator("#crumb button").first.click();assert p.locator("#kind").input_value()=="7"
            p.locator("#types summary").click()
            for i,f in enumerate(model["files"]):
                p.locator("#file").select_option(str(i))
                for k,item in f["rows"].items():
                    p.locator("#kind").select_option(str(k))
                    assert json.loads(p.locator("#raw").text_content())==item["raw"]
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if width==1080:p.screenshot(path=str(ROOT/"tmp/type-view.png"))
            p.locator("#b").click();p.locator("#ai summary").click()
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
            if width==1080:p.locator("#ai summary").click();p.evaluate("window.scrollTo(0,0)");p.screenshot(path=str(ROOT/"tmp/types-ai.png"),full_page=True)
            p.locator("#a").click();assert p.locator("#types").is_visible()
        app.close()
    assert not errors and all(u.startswith("file:")for u in urls)
    return dict(page=digest(PAGE),widths=[360,1080],files=len(model["files"]),views=sum(len(f["rows"])for f in model["files"]),tasks=len(model["rows"]),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        r=check()
        if "--record"in sys.argv:save("screen",r)
        print(r)
