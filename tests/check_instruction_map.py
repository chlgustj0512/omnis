"""Render an offline page from verified runs only. Test every choice and figure."""
from test_instruction import ROOT,OUT,EXE,calls,get,save,Path,sys,json,checked,digest
from test_instruction_links import SAMPLE,TARGET
from test_instruction_games import VALUE

PAGE=OUT/"OMNIS_세경기.html"
TEMPLATE=ROOT/"tests/instruction_map.html"
THREE=OUT/"보너스3.ons"
GO="go 여러경기.omni --lock 점수.lock --library 점수.ons"
COMMANDS=[GO,"layout 여러경기.omni --lock 점수.lock --library 점수.ons --callers "+TARGET,
          "lock 새점수.lock 보너스3.ons 경기 리그","go 여러경기.omni --lock 새점수.lock --library 보너스3.ons"]
def render():
    r=get("games")
    assert digest(SAMPLE)==r["source"] and digest(THREE)==r["variants"][3]["library"]
    src=SAMPLE.read_text("utf8").splitlines()
    groups=get("callers")["demo"]["query"]["callers"]
    snippets=[]
    for n,g in enumerate(groups):
        for row in g["sites"]:
            line=src[row["line"]-1]
            assert row["id"]in line and line.startswith(row["path"]+" ")
            part=line.split(" @id:")[0]
            if part not in snippets:snippets.append(part)
    assert [line.count("리그::계산(")for line in snippets]==[2,1]
    d=dict(variants=r["variants"],callers=groups,source="\n\n".join(snippets),
           commands=["./omnis.exe "+s for s in COMMANDS])
    return TEMPLATE.read_text("utf8").replace("__GAMES__",json.dumps(d,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")).encode()
def check():
    from playwright.sync_api import sync_playwright
    assert PAGE.read_bytes()==render()
    errors=[];urls=[]
    with sync_playwright()as pw:
        app=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                headless=True,chromium_sandbox=True)
        p=app.new_page(offline=True)
        p.on("pageerror",lambda e:errors.append(str(e)));p.on("request",lambda r:urls.append(r.url))
        for width in (360,1080):
            p.set_viewport_size(dict(width=width,height=980));p.goto(PAGE.as_uri())
            assert p.locator("#total").text_content()=="39점"
            p.screenshot(path=str(ROOT/f"tmp/game-{width}.png"),full_page=True)
            p.locator("details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            assert p.locator("tbody td").all_text_contents()==["예선","4줄","1-2","8번","예선","4줄","1-2","14번","결승","8줄","2-2","7번"]
            assert p.locator("#commands").text_content().splitlines()==["./omnis.exe "+v for v in COMMANDS]
            for i,r in enumerate(get("games")["variants"]):
                p.locator("button").nth(i).click()
                assert p.locator("button[aria-pressed=true]").all_text_contents()==[str(i)+"점"]
                for elem,value in zip(("early","last","total"),r["scores"]):
                    assert p.locator("#"+elem).text_content()==str(value)+"점"
                assert p.locator("#revision").text_content()==r["revision"]
                assert p.locator("#image").text_content()==r["artifact"]
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        app.close()
    assert not errors and all(s.startswith("file:")for s in urls)
    return dict(widths=[360,1080],variants=6,sites=3,page=digest(PAGE),externalRequests=0)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--export"in sys.argv:
        if not THREE.exists():checked(EXE,"patch",calls.LIB,json.loads(calls.LIB.read_bytes())["revision"],THREE,VALUE,"value","3")
        PAGE.write_bytes(render())
    else:
        result=check();print(result)
        if "--record"in sys.argv:save("screen",result)
