"""Generate a self-contained explorer of real native results and exercise all rows."""
import json,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from trial_roles import OUT,ROOT,read,cli,seal,digest
TEMPLATE=ROOT/"src/values/역할지도.html"
VIEW=OUT/"OMNIS_역할지도.html"
FILES=[(OUT/"전시요금.ons","전시 요금","기획전시 관람객이 있을 때만 요금을 바꾼다면 어떤 0을 고르면 될까요? 함수 이름을 눌러 호출 조건을 살펴보세요."),
       (OUT/"겹친역할.ons","겹친 역할","이름 있는 인자와 필드, 중첩 조건, 반복문 안에서 값이 어떤 위치에 쓰였는지 살펴보세요."),
       (OUT/"라운드판정.ons","신호 판정","모름, 참, 거짓인 경우에 각각 어떤 문장을 돌려주는지 확인해 보세요.")]

def sample_data():
    return [dict(title=title,intro=intro,doc=json.loads(cli("value-roles",p,read(p)["revision"]))) for p,title,intro in FILES]

def render(data):
    body=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    s=TEMPLATE.read_text("utf8")
    assert s.count("/*DATA*/null")==1
    return s.replace("/*DATA*/null",body).encode()

def check():
    from playwright.sync_api import sync_playwright
    samples=sample_data()
    assert VIEW.read_bytes()==render(samples)
    errors=[]
    total=0
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        page=b.new_page(offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:None if r.url==VIEW.as_uri() else errors.append(r.url))
        page.goto(VIEW.as_uri())
        for width in (360,1080):
            page.set_viewport_size(dict(width=width,height=900))
            for i,sample in enumerate(samples):
                page.select_option("#sample",str(i))
                rows=sample["doc"]["sites"]
                assert page.locator("#list button").count()==len(rows)
                page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
                for j,row in enumerate(rows):
                    page.locator("#list button").nth(j).click()
                    assert row["statement"]["id"] in page.locator("#ids").inner_text()
                    assert row["owner"]["name"] in page.locator("#fn").inner_text()
                    assert str(row["at"])+"번째 값" in page.locator("#place").inner_text()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),(width,i,j)
                    total+=1
            page.locator("#query").fill("모름일 때")
            assert page.locator("#list button").count()==1 and "신호 대기" in page.locator("#amount").inner_text()
            page.locator("#query").fill("찾을 수 없는 글자열")
            assert page.locator("#detail").is_hidden()
            page.select_option("#sample","0")
            page.locator("#query").fill("특별")
            assert page.locator("#list button").count()==1 and "기획전시요금" in page.locator("#links").inner_text()
            assert "인원" in page.locator("#links").inner_text() and "참일 때" in page.locator("#links").inner_text()
            def upload(payload):
                page.locator("#upload").set_input_files(dict(name="검사.json",mimeType="application/json",buffer=payload))
            upload(b"{}")
            page.wait_for_function("document.getElementById('msg').textContent.length>0")
            payload=json.dumps(samples[2]["doc"],ensure_ascii=False).replace("신호 대기","<b>신호 대기</b>").encode()
            upload(payload)
            page.wait_for_function("document.getElementById('title').textContent==='검사.json'")
            page.locator("#query").fill("모름일 때")
            assert page.locator("#amount").locator("b").count()==0 and "<b>" in page.locator("#amount").inner_text()
        b.close()
    assert total==54 and not errors,errors
    return dict(view=digest(VIEW),widths=[360,1080],visits=total,external=0,imports=4)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        for (q,_,_),src in zip(FILES,["edit/전시요금.omni","edit/겹친역할.omni","control/라운드판정.omni"]):
            if not q.exists():cli("pack",q,ROOT/"examples"/src)
            assert cli("run",q)==cli("run",ROOT/"examples"/src)
        data=render(sample_data())
        if not VIEW.exists():VIEW.write_bytes(data)
        assert VIEW.read_bytes()==data
    else:
        result=check()
        seal(OUT/"explorer.json",result)
        print(result)
