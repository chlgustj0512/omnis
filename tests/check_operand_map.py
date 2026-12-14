"""Render a self-contained example only from the validated trace and assessment."""
from test_operand_view import ROOT,OUT,EXE,get,save,Path,digest,sys,json,SAMPLE,star
from operand_lookup import wire
PAGE=OUT/"OMNIS_한줄안의계산.html"
TEMPLATE=ROOT/"tests/operand_map.html"
COMMANDS=["go 별나누기.omni","layout 별나누기.omni --operands "+star(1),
          "go 별나누기.omni 표시등","layout 별나누기.omni --operands "+star(2),
          "go 별나누기.omni 신호","layout 별나누기.omni --operands "+star(3)]
LABELS={"named":"이름표","rows":"행","groups":"묶음","filter":"조건 검색","terms":"후보 선택"}
def data():
    assert get("controls")["cases"]["list97"]["omnis"]["patchRequest"]["o200k_base"]==363
    assert get("delta")["cases"]["list97"]["request"]["o200k_base"]==68
    r=get("operand-view")
    assert r["source"]==digest(SAMPLE)
    lines=SAMPLE.read_text("utf8").splitlines()
    examples=[]
    def add(tag,first,topic,parts):
        d=r["views"][tag];name=d["selected"]["function"]
        expected={j:(line,value,len(args))for j,k,line,t,value,args in d["rows"]}
        assert sorted(expected)==sorted(p[0]for p in parts if type(p)is tuple)
        result=[]
        for part in parts:
            if type(part)is str:result.append(part);continue
            pc,symbol,arity,title,body=part
            line,value,count=expected[pc]
            assert arity==count and symbol==value
            shown={"or":"또는","false":"거짓","unknown":"논리.모름","concat":"bits.concat"}.get(value,value)
            result.append([shown,pc,line,title,body])
        no=len(examples)
        lo=d["selected"]["line"]-1
        source="\n".join(line.split(" @id:")[0]for line in lines[lo:max(v[0]for v in expected.values())])
        cmd="\n".join("./omnis.exe "+s for s in COMMANDS[2*no:2*no+2])
        examples.append(dict(name=name,topic=topic,parts=result,answer=r["answers"][name],first=first,
                             command=cmd,source=source))
    add("stars",14,"별 10개에서 3개를 잃고 2개를 얻은 뒤 네 명이 나눕니다.",[
        "(",
        (5,"10",0,"처음 가진 별은 10개","이 숫자는 계산에 바로 쓰이는 정수입니다."),
        (10,"+",2,"두 수를 더합니다","10에 음수인 −3을 더하니 별이 7개 남습니다."),"(",
        (9,"-",1,"뒤의 수에 음수 부호를 붙입니다","3을 −3으로 바꿉니다. 앞의 +가 그 수를 10에 더합니다."),
        (8,"3",0,"잃은 별의 개수는 3개","3을 읽은 뒤 따로 − 부호를 적용합니다."),")",
        (15,"+",2,"두 번째 덧셈입니다","앞에서 계산한 7에 +2를 더해 9를 만듭니다."),"(",
        (14,"+",1,"이 +는 숫자 하나에 붙는 부호입니다","괄호 안의 +2는 양수 2입니다. 왼쪽 숫자와 더할 때 쓰는 +와 입력 개수가 다릅니다."),
        (13,"2",0,"추가로 얻은 별은 2개","부호를 붙이기 전 숫자 2입니다."),"))",
        (23,"/",2,"9를 4로 나눕니다","한 명이 받는 양은 2와 4분의 1입니다. 결과를 정확한 분수로 남깁니다."),
        (22,"4",0,"별을 나눠 받을 사람은 네 명","원문의 다음 줄에서 모은 별을 이 수로 나눕니다.")])
    add("lights",7,"왼쪽 세 칸과 오른쪽 두 칸을 한 줄로 잇습니다.",[
        (7,"concat",2,"두 비트열을 순서대로 잇습니다","각 칸에 0 또는 1이 들어갑니다. 001 뒤에 01을 붙이면 다섯 칸짜리 00101이 됩니다."),"(",
        (4,"0b001",0,"앞쪽의 0도 두 칸을 차지합니다","0b는 0과 1로 된 비트열의 시작 표시입니다. 그 뒤에 세 칸이 있습니다."),",",
        (6,"0b01",0,"오른쪽의 두 칸입니다","01에도 첫 칸이 있습니다. 앞자리 0을 빼면 전체 칸 수가 달라집니다."),")"])
    add("signal",4,"한쪽은 아직 모릅니다. 다른 쪽은 거짓입니다.",[
        (4,"unknown",0,"아직 판정할 수 없는 상태입니다","확인되지 않은 쪽이 있어서 전체 결과도 모름으로 남습니다."),
        (8,"or",2,"둘 중 하나라도 참인지 확인합니다","거짓인 한쪽만으로는 다른 쪽이 참일 가능성을 지울 수 없습니다."),
        (7,"false",0,"이쪽은 거짓으로 확인했습니다","아직 모르는 상태와 구별해 기록합니다.")])
    scores=[]
    for k,name in LABELS.items():
        s=get("operand-"+k if k in ("filter","terms")else "operand-trial")["summary"][k]["both"]
        scores.append(dict(name=name,found=s["found"],hold=s["hold"],wrong=s["wrong"],
                     model=s["modelTokens"]["perCorrect"],**{u:v["perCorrect"]for u,v in s["cold"].items()}))
    return dict(examples=examples,scores=scores)
def render():return TEMPLATE.read_text("utf8").replace("__DATA__",wire(data()).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    errors=[];urls=[];model=data()
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=930));p.goto(PAGE.as_uri())
            assert p.locator("#answer").text_content()=="9/4"
            p.screenshot(path=str(ROOT/f"tmp/operand-{width}.png"),full_page=True)
            p.locator("details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            for n,s in enumerate(model["examples"]):
                p.locator("nav button").nth(n).click()
                assert p.locator("#answer").text_content()==s["answer"]
                assert p.locator("#command").text_content()==s["command"]
                for label,pc,line,title,detail in (part for part in s["parts"]if type(part)is list):
                    p.locator(f'[data-pc="{pc}"]').click()
                    assert p.locator("#title").text_content()==title and p.locator("#meaning").text_content()==detail
                    assert p.locator("#expr button[aria-pressed=true]").all_text_contents()==[label]
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            for k in ("model","o200k_base","cl100k_base","qwen"):
                p.locator("#unit").select_option(value=k)
                assert p.locator("tbody td:last-child").all_text_contents()==[f"{a[k]:.2f}"for a in model["scores"]]
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(s.startswith("file:")for s in urls)
    return dict(widths=[360,1080],markers=15,units=4,page=digest(PAGE),externalRequests=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        result=check();print(result)
        if "--record"in sys.argv:save("screen",result)
