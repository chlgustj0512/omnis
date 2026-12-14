from test_layout import ROOT,EXE,OUT,Path,sys,json,get,save,digest,checked,calls
from statistics import median
from itertools import product

PAGE=OUT/"OMNIS_실행배치.html"
TEMPLATE=ROOT/"tests/layout_map.html"
def render():
    r=get("trace")
    data=dict(league=r["league"]["full"],cases=[dict(n=c["n"],**{k:c["measured"][k]["tokens"]
                 for k in ("all","target")})for c in r["recursive"]])
    assert [v["function"]for v in data["league"]["functions"]]==["주함수","계산","주함수","보너스","보너스","계산"]
    assert [v.get("module")for v in data["league"]["functions"]]==[None,"경기",None,"훈련","경기","훈련"]
    text=checked(EXE,"show",calls.LIB).stdout.decode()
    for fragment in ("선수.점수 + 경기::보너스()","4-2 return value:3","5-2 return value:2","선수.점수 * 훈련::보너스()"):
        assert fragment in text
    return TEMPLATE.read_text("utf8").replace("__DATA__",json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")).encode()

def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    r=get("trace");errors=[];urls=[]
    with sync_playwright()as pw:
        edge=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        app=pw.chromium.launch(executable_path=str(edge)if edge.exists()else None,headless=True,chromium_sandbox=True)
        tab=app.new_page(offline=True)
        tab.on("pageerror",lambda e:errors.append(str(e)))
        tab.on("request",lambda q:urls.append(q.url))
        for width in (360,1120):
            tab.set_viewport_size(dict(width=width,height=990));tab.goto(PAGE.as_uri())
            tab.screenshot(path=str(ROOT/f"tmp/layout-{width}.png"),full_page=True)
            tab.locator("details").evaluate_all("list=>list.forEach(x=>x.open=true)")
            for i,fn in enumerate(r["league"]["full"]["functions"]):
                tab.locator("button").nth(i).click()
                assert tab.locator("#uid").text_content()==fn.get("id","이 원문에는 고정 번호가 없습니다.")
                assert tab.locator("#title").text_content().endswith(fn["function"])
                assert tab.locator("#position").text_content().endswith(f'실행 {fn["slot"]}번' if "slot"in fn else "제외")
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            for n,unit in product((3,24,97),("o200k_base","cl100k_base","qwen")):
                tab.locator("#size").select_option(value=str(n))
                tab.locator("#rule").select_option(value=unit)
                for selector,arm in [("full","all"),("focused","target")]:
                    t=median(x["measured"][arm]["tokens"][unit]for x in r["recursive"]if x["n"]==n)
                    assert tab.locator("#"+selector).text_content()==f"{t:,} 토큰"
                assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(x.startswith("file:")for x in urls),(errors,urls)
    return dict(widths=[360,1120],functions=12,tokenPairs=18,externalRequests=0,page=digest(PAGE))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:PAGE.write_bytes(render())
    else:
        r=check()
        if "--record"in sys.argv:save("screen",r)
        print(r)
