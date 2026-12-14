from test_requirements import ROOT,OUT,get,digest,save,sys,json
PAGE=OUT/"OMNIS_필요한기능.html"
TEMPLATE=ROOT/"tests/requirements_map.html"
FEATURES={
 "fixed":("고정 폭 정수","정수의 폭이 정해져 있습니다"),
 "bits":("비트열","앞자리 0까지 보존합니다"),
 "tasks":("작업","작업에 쓰는 자료형이 있습니다"),
 "scope":("작업 범위","이 파일이 요구하는 단계를 확인했습니다"),
 "arrays":("배열","길이가 정해진 배열을 씁니다"),
 "listReplace":("목록 교체","목록의 한 자리를 바꿉니다"),
 "textRead":("글자 읽기","글자의 바이트를 읽습니다"),
 "textBuild":("글자 조립","글자를 이어 붙이거나 복원합니다")}
def data():
    evidence=get("evidence")["cases"];programs=[]
    for case,name,title,caption in [
        ("list","목록 한 칸","어느 문장에서 목록을 바꾸나요?","정수한칸.omni는 선택한 위치와 이전 값이 맞을 때 목록의 한 요소를 교체합니다."),
        ("bits","별 나누기","분수 계산 파일에 왜 비트열이 있을까요?","같은 파일의 표시등 함수에서 0b001과 0b01을 이어 붙입니다. 계산만 실행해도 표시등 함수는 파일에 남아 있습니다."),
        ("examples/tasks/게임입력전달.omni","게임 입력","여러 값을 한꺼번에 건넵니다","게임 입력은 좌표와 버튼, 압력을 묶음으로 전달합니다. 작업 범위와 자료형 버튼을 번갈아 눌러 보세요."),
        ("examples/files/읽기인계.omni","파일 인계","파일 읽는 일을 다음 작업에 맡깁니다","파일을 건네받는 자료형이 있습니다. 여기에서 파일 접근 권한을 부여하지는 않습니다."),
        ("examples/tasks/정리순서.omni","뒷정리","일을 마칠 때 실행할 정리 동작입니다","작업 자료형과 정리 명령이 함께 있습니다. 작업 범위 버튼으로 정리 명령의 위치를 확인할 수 있습니다."),
        ("texts/both","한글 조립","글자를 만들고 길이를 측정합니다","‘한’과 ‘글’을 이어 붙인 후 바이트 길이를 읽습니다. 두 기능은 다른 명령에 들어 있습니다."),
        ("contracts","옴니스 검사기","검사기도 같은 방식으로 읽습니다","검사기 자체의 실행 파일입니다. 여러 번 쓰인 기능은 정해진 순서에서 처음 확인한 근거 하나만 표시합니다.")]:
        d=evidence[case];r=d["report"];points={}
        for feature,site in r["reasons"].items():
            label,meaning=FEATURES[feature]
            if feature=="scope":meaning="필요한 작업 범위는 "+str(r["scope"])+"단계입니다"
            if "type"in site:
                detail="자료형 "+str(site["type"])+"번"
                if "width"in site:detail+=" · "+str(site["width"])+"칸"+(" · 부호 있음"if site.get("signed")else"")
                else:detail+=" · "+site["family"]+(" · "+site["itemFamily"]if site.get("itemFamily")else"")
                detail+=". 자료형 표에서 확인한 근거이므로 원문의 특정 줄을 추측하지 않습니다."
            else:
                detail=f'문장 {site["path"]} · {site["instructionLine"]}번째 줄 · 함수 {site["slot"]}번의 명령 {site["pc"]}번 · '+site.get("operator",site["operation"])
            points[feature]=[label,meaning,detail]
        programs.append(dict(name=name,title=title,caption=caption,points=points,data=d))
    cases=[]
    seal=get("typed-lookup")["cases"];measure=get("repeated")["cases"]
    for i,name,note in [
        (0,"수 하나에 붙은 +","14번은 수 하나에 붙는 양수 부호입니다. 같은 줄의 10번과 15번은 두 정수를 더합니다."),
        (1,"두 수를 더하는 +","덧셈 명령이 10번과 15번에 있습니다. 둘 중 앞에 있는 것을 임의로 고르지 않습니다."),
        (4,"아직 모르는 값","모름은 값이 존재합니다. 거짓과도 구별됩니다. 이 값의 위치를 조회할 수 있습니다."),
        (20,"이 파일에 없는 참","같은 함수에 모름과 거짓이 있지만 참은 없습니다. 값이 없어서 찾지 못한 경우입니다."),
        (6,"3칸 중 1001","두 번째 칸에 한 번 나옵니다. 명령 번호는 목록 안의 순번과 다릅니다."),
        (8,"24칸 중 1017","같은 형식의 정수 목록입니다. 번호가 연속이라고 가정하지 않습니다."),
        (10,"97칸 중 1058","1058은 한 곳에만 있습니다. 정수 97개를 빠짐없이 대조했습니다."),
        (11,"97칸 중 777","777이 맨 앞과 맨 끝에 있습니다. 하나로 합쳐 버리면 잘못된 위치를 반환하게 됩니다.")]:
        x=seal[i];y=measure[i];out=x["reply"];typ,token,inputs=x["query"]
        assert y["index"]==i==x["index"]
        title="명령 "+str(out["pc"])+"번"if "pc"in out else ("여러 곳이라 보류합니다"if out["reason"]=="E_MULTIPLE"else"일치하는 곳이 없습니다")
        sig="찾을 값 "+token+" · 입력 "+str(len(inputs))+"개 · 결과 자료형 "+str(typ)+"번"
        cases.append(dict(name=name,title=title,note=note,reply=out,signature=sig,rows=y["rows"],auto=y["auto"]))
    return dict(programs=programs,cases=cases)
def render():
    return TEMPLATE.read_text("utf8").replace("__DATA__",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    errors=[];urls=[];model=data()
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda x:errors.append(str(x)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=860));p.goto(PAGE.as_uri())
            p.locator("#body summary").click()
            for i,doc in enumerate(model["programs"]):
                p.locator("#program").select_option(str(i))
                assert json.loads(p.locator("#raw").text_content())==doc["data"]["report"]
                for j,(label,meaning,place)in enumerate(doc["points"].values()):
                    p.locator("#buttons button").nth(j).click()
                    assert p.locator("#cause").text_content()==meaning and p.locator("#place").text_content()==place
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#b").click();p.locator("#exact summary").click()
            for i,doc in enumerate(model["cases"]):
                p.locator("#query").select_option(str(i))
                assert json.loads(p.locator("#record").text_content())==doc["reply"]
                for unit in ("bytes","o200k_base","cl100k_base","qwen"):
                    p.locator("#unit").select_option(unit)
                    expected=[format(doc[k]["bytes"]if unit=="bytes"else doc[k]["internal"][unit],",")for k in ("rows","auto")]
                    assert p.locator("#money b").all_text_contents()==expected
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator("#a").click();assert p.locator("#body").is_visible()
        app.close()
    assert not errors and all(url.startswith("file:")for url in urls)
    return dict(widths=[360,1080],page=digest(PAGE),externalRequests=0,queries=len(model["cases"]),
                programs=len(model["programs"]),features=sum(len(p["points"])for p in model["programs"]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check();print(result)
        if "--record"in sys.argv:save("screen",result)
