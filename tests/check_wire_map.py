from test_wire_profile import ROOT,OUT,get,digest,sys,save,json
PAGE=OUT/"OMNIS_실행전확인.html"
TEMPLATE=ROOT/"tests/wire_map.html"
def data():
    r=get("rules")["examples"]
    assert r["simple"]["prefixBytes"]==1 and r["bits"]["bits"] and r["list"]["listReplace"]
    assert r["contracts"]["scope"]==7 and r["trap"]["prefixBytes"]==1
    return [
        ["첫 계산","2를 3으로 나누면 얼마일까요?","첫계산.omni의 기능 표지는 1바이트입니다. 분수 계산은 기본 규격에 들어 있습니다.",
         "표지를 읽는 것만으로는 계산 결과를 알 수 없습니다. 직접 실행하면 2/3라는 정확한 분수가 나옵니다.",r["simple"]],
        ["별 나누기","계산과 표시등이 한 파일에 있습니다","별나누기.omni에는 기호를 이어 붙여 0b00101을 만드는 함수도 있습니다. bits가 참입니다.",
         "별을 나누는 계산만 실행해도 파일에 남은 표시등 함수 때문에 비트열을 다룰 수 있는 판독기가 필요합니다.",r["bits"]],
        ["목록 한 칸","목록에서 값 하나를 바꿉니다","정수한칸.omni는 목록의 한 칸을 교체합니다. listReplace가 참입니다.",
         "파일에 이 기능이 있어도 같은 값이 두 군데라면 어느 칸을 바꿀지 결정할 수 없습니다. 예제는 그때 선택을 멈춥니다.",r["list"]],
        ["검사기","큰 파일도 표지는 짧습니다","검사기 contracts.obc에는 여러 모듈이 들어 있습니다. scope가 7이면 파일 조각까지 다루는 규격입니다.",
         "scope는 파일을 어떤 규칙으로 읽을지 알려 주는 단계입니다. 실제로 파일을 읽었다는 기록이나 접근 허가로 쓸 수 없습니다.",r["contracts"]],
        ["0으로 나누기","검사를 통과해도 계산은 실패할 수 있습니다","1을 0으로 나누는 예제도 검사할 수 있습니다. 이때 계산 자체는 하지 않습니다.",
         "profile은 이 파일의 정보를 정상적으로 보여 줍니다. run으로 실제 계산을 시작하면 E_ZERO_DIVIDE 오류가 납니다.",r["trap"]]]
def render():
    return TEMPLATE.read_text("utf8").replace("__DATA__",json.dumps(data(),ensure_ascii=False).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=840));p.goto(PAGE.as_uri())
            p.locator("#open summary").click()
            for i,(label,title,desc,why,d)in enumerate(data()):
                p.locator("nav button").nth(i).click()
                assert p.locator("#title").text_content()==title
                assert json.loads(p.locator("#output").inner_text())==d
                assert p.locator("nav [aria-pressed=true]").all_text_contents()==[label]
                assert sum(int(n.replace(",",""))for n in p.locator("section b").all_text_contents())==d["bytes"]
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(s.startswith("file:")for s in urls)
    return dict(widths=[360,1080],examples=5,page=digest(PAGE),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check();print(result)
        if "--record"in sys.argv:save("screen",result)
