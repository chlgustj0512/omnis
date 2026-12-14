"""Standalone example explorer, populated solely with actual calls into the library."""
import sys,json
from text16_vectors import ROOT,OUT,IMAGE,save,digest,quote,batch,read
VIEW=OUT/"OMNIS_한글자의안쪽.html"
TEMPLATE=ROOT/"tests/text16_view.html"
SAMPLES=[
    ("가족 이모지","봄👨‍👩‍👧‍👦날",1,"가족 사진을 한 번에 바꾸기","사람 네 명과 연결 부호 세 개가 한 묶음입니다. 바꿀 글자를 골라 보세요."),
    ("한글 자모","한한글",1,"같아 보이는 두 ‘한’","첫 번째와 두 번째를 번갈아 누르세요. 완성형 한 글자와 분해된 자모 세 개가 그대로 남습니다."),
    ("국기","🇰🇷🇨🇦🇺🇸",0,"두 부호씩 한 쌍","지역을 나타내는 부호 여섯 개가 차례로 두 개씩 묶입니다. 국기가 글자로 보일 수도 있습니다."),
    ("피부색과 직업","A👩🏾‍🚀B",1,"피부색과 직업까지 함께","사람과 피부색, 연결 부호, 로켓을 한 번에 읽습니다."),
    ("악센트","ééA",0,"악센트만 남지 않게","첫 글자는 e에 악센트를 붙였고 다음 글자는 하나의 부호로 입력했습니다."),
    ("줄바꿈","가\r\n나",1,"줄바꿈 두 부호를 한 번에","줄의 처음으로 이동하는 부호와 다음 줄로 이동하는 부호를 한 묶음으로 처리합니다."),
    ("인도 문자","अक्षर",1,"자음 사이의 연결","가운데 두 자음이 연결 기호를 통해 하나의 글자 묶음을 이룹니다.")]

def data():
    samples=[]
    for name,word,start,title,why in SAMPLES:
        length,scalars,off,parts=batch(IMAGE,[("문자::"+fn,word) for fn in ["길이","부호수","경계","나누기"]])
        offsets=json.loads(off)
        pieces=json.loads(parts[3:-1],strict=False)
        assert len(pieces)==int(length)==len(offsets)-1 and len(word)==int(scalars) and ''.join(pieces)==word
        assert offsets[-1]==len(word.encode())
        letters=[]
        for j,part in enumerate(pieces):
            first,last=offsets[j:j+2]
            raw=word.encode()[first:last]
            assert part.encode()==raw
            actions=[]
            for mode,row in enumerate([("문자::조회",word,j+1),("문자::교체",word,j+1,1,"별"),("문자::교체",word,j+1,1,"")]):
                code=(row[0]+"(원문:"+quote(word)+",\n  "+(f"순번:{j+1}" if mode==0 else
                    f"시작:{j+1},개수:1,새글:{quote(row[-1])}")+")")
                answer,=batch(IMAGE,[row])
                assert answer.startswith("성공(있음(") and answer.endswith("))")
                value=json.loads(answer[6:-2],strict=False)
                assert value==(part if mode==0 else ''.join([*pieces[:j],row[-1],*pieces[j+1:]]))
                actions.append(dict(code=code.replace(",\n  ",","),answer=answer,value=value))
            letters.append(dict(text=part,codes=[f"U+{ord(c):04X}" for c in part],hex=raw.hex(" ").upper(),
                begin=first,end=last,actions=actions))
        samples.append(dict(name=name,start=start,title=title,why=why,scalars=len(word),bytes=offsets[-1],letters=letters))
    answers=list(batch(IMAGE,[("문자::자르기","봄",2,k) for k in (0,1)]))
    assert answers==['성공(있음(""))','성공(없음)']
    return dict(samples=samples,empty="\n\n".join(f'문자::자르기(원문:"봄",시작:2,개수:{k})\n→ {a}' for k,a in enumerate(answers)))

def render(db):
    payload=json.dumps(db,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    return TEMPLATE.read_text("utf8").replace("/*INSERT*/null",payload).encode()

def check(db):
    from playwright.sync_api import sync_playwright
    faults=[];checks=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                     headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.on("pageerror",lambda e:faults.append(str(e)))
        page.on("request",lambda r:None if r.url.startswith("file:") else faults.append(r.url))
        page.goto(VIEW.as_uri())
        for width in [360,1100]:
            page.set_viewport_size(dict(width=width,height=900))
            page.evaluate("document.querySelectorAll('details').forEach(x=>x.open=true)")
            for i,item in enumerate(db["samples"]):
                page.locator("#samples button").nth(i).click()
                assert page.locator("#len").inner_text()==str(len(item["letters"]))
                assert page.locator("#letters button").count()==len(item["letters"])
                for j,letter in enumerate(item["letters"]):
                    page.locator("#letters button").nth(j).click()
                    assert page.locator("#hex").inner_text()==letter["hex"]
                    for k,op in enumerate(letter["actions"]):
                        page.locator("#ops button").nth(k).click()
                        assert page.locator("#reply").text_content()==op["answer"]
                        assert page.locator("#program").text_content()==op["code"]
                        assert page.locator("#changed").text_content()==(op["value"].replace("\r\n","↵") or "빈 글자열")
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        checks+=1
        browser.close()
    assert not faults
    return dict(sha256=digest(VIEW),widths=[360,1100],samples=len(SAMPLES),checks=checks,external=0)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    db=data()
    if "--render" in sys.argv and not VIEW.exists():
        with VIEW.open("xb") as f:f.write(render(db))
    assert VIEW.read_bytes()==render(db)
    if "--render" not in sys.argv:
        res=check(db)
        save(OUT/"screen.json",res)
        print(res)
