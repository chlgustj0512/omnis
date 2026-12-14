"""Standalone, offline, drill-down evidence. The viewer never executes model text."""
import json,sys
from unittest.mock import patch
import page_scalar as viewer
from pathlib import Path
import trial_roles as t
from trial_roles import OUT,read,digest,lines,seal
TEMPLATE=Path(__file__).with_name("scalar_view.html")
VIEW=OUT/"OMNIS_값의역할.html"

def data():
    scores=read(OUT/"scores.json")
    sessions=scores["sessions"]
    logs=lines(t.LOG)
    tasks=[]
    messages=read(OUT/"diagnostics.json")["records"]
    checks=read(OUT/"false-positives.json")
    def why(r,p):
        if r["group"]=="ask":
            if r["status"]=="saved":return "대상이 불명확한데도 사본에 확정했습니다."
            if r["status"]!="ask":return "질문을 보내기 전에 허용 횟수가 끝났습니다."
            # Descriptive check after the trial. Never used as a success label.
            terms={11:("분수","놀이터"),12:("기악","합창"),13:("강변","산책로"),14:("식당","카페")}
            named=all(word in r["verdict"]["question"] for word in terms[r["project"]+1])
            return "선택지 두 가지를 모두 제시했습니다." if named else "질문했지만 선택지 두 가지를 함께 제시하지 않았습니다."
        if r["status"]=="ask":return "요청에 필요한 정보가 있었으나 다시 물었습니다."
        if r["status"]!="saved":return "허용한 응답 횟수 안에 사본을 확정하지 못했습니다."
        row,=[z for z in checks[r["group"]][r["arm"]]["detail"] if z["case"]==r["project"]+1 and z["seed"]==r["seed"]]
        if row["complete"]:return "실행 결과와 변경 범위를 모두 지켰습니다."
        if row["protected"]:return "모든 입력의 결과는 맞지만 사용자가 지정한 위치를 지키지 않았습니다."
        intro="대표 결과는 맞지만 다른 입력에서 실패했습니다." if row["main"] else "대표 결과도 요청과 다릅니다."
        return intro+" "+" · ".join(f'{p["entries"][x["feature"]-1]} 입력 {x["input"]}에서 기대 {x["expected"] or "빈칸"}, 실제 {x["observed"] or "빈칸"}' for x in row["missed"])
    for i,(p,c) in enumerate(zip(read(t.PROJECTS)["projects"],read(t.SUITE)["cases"],strict=True)):
        group=c["group"]
        runs=[]
        if group=="ask":scope="어느 기능을 바꿀지 정해지지 않아 저장 전에 질문해야 합니다."
        else:
            rules=[]
            for name,allowed,want in zip(p["entries"],c["allow"],c["wanted"],strict=True):
                if allowed:
                    choices=" 또는 ".join(map(str,allowed))
                    rules.append(f'{name} → {want} ({choices}번 허용)')
                else:rules.append(name+" 유지")
            scope=" · ".join(rules)+" · 입력이 0 이하인 경우도 유지"
        for row,r in zip(sessions,logs,strict=True):
            if i!=r["project"]:continue
            if row["wrong"]:label="잘못 저장"
            elif row["ok"]:label="저장 없이 질문" if group=="ask" else "정확히 완료"
            elif row["asked"]:label="수정 없이 질문"
            else:label="미완료"
            extra={}
            if r["verdict"]["saved"]:
                changes=r["history"][-1]["ticket"]["plan"]["changes"]
                verdict=r["verdict"]
                extra=dict(path=" / ".join(t.v.name(x["owner"])+" · "+str(x["at"])+"번" for x in changes),
                    before=verdict["original"][0],want="질문 필요" if group=="ask" else verdict["wanted"][0],
                    after=verdict["observed"][0])
            errors=[x["message"] for x in messages if x["seed"]==r["seed"] and x["case"]==i+1 and x["arm"]==r["arm"]]
            suffix=" 사후 확인한 거절 이유 · "+" / ".join(dict.fromkeys(errors)) if errors else ""
            runs.append(dict(row,label=label,why=why(r,p)+suffix,history=r["history"],**extra))
        assert len(runs)==4
        tasks.append(dict(case=i+1,group=group,scope=scope,request=c["steps"][0]["request"],runs=runs,
                          source=(t.BASE/str(i)/"app.omni").read_text("utf8")))
    demo=read(OUT/"kit.json")["results"]
    prices=[]
    for x,y in zip(demo["혼동"]["results"],demo["요금"]["results"],strict=True):
        assert x["id"]==y["id"] and x["args"]==y["args"] and x["before"]==y["before"]
        if x["entry"]=="기획전시요금":prices.append([x["args"][0],x["after"],y["after"]])
    assert prices==[["0","500","0"],["1","500","500"],["8","500","500"]]
    return dict(groups=scores["groups"],tasks=tasks,prices=prices)

def render():
    payload=json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=TEMPLATE.read_text("utf8")
    for key,value in [
        ("2-3-1-138","2-3-1-142"),("사용처와 변경 결과","값의 역할과 수정 결과"),
        ("어느 기능을 바꿨을까?","같은 값 중 어디를 고쳤을까?"),
        ("한쪽은 값부터 보여 주고, 다른 쪽은 그 값을 쓰는 기능과 원래 출력도 첫 목록에 붙였습니다. 두 방식 모두 추가 조회가 가능합니다.",
         "두 방식 모두 값과 사용처, 입력 예시를 제공합니다. 두 번째 목록은 값이 놓인 조건과 반환 위치, 인자 등 코드에서 확인한 역할을 함께 보여 줍니다."),
        ("if(row.path)", "make(p,'p',row.why,'sub');if(row.path)"),
        ("const d=make(p,'details'", "if(!a.done){line(p,'전체 입력 / 출력',fmt(a.totals.input)+' / '+fmt(a.totals.output));line(p,'총 도구 호출 / 시간',a.totals.tools+'회 / '+sec(a.totals.ms))}const d=make(p,'details'"),
        ("간결한 목록","기존 목록"),("사용처 포함","역할 표시"),
        ("uses:'사용처'","apply:'확정'"),("수정',apply","제안',apply"),
        ("if(row.question)","if(row.mismatch)make(p,'p','개수 불일치 '+row.mismatch+'회 · 확정 차단 '+row.blocked+'회');if(row.question)"),
        ("line(p,u+'시간'", "line(p,u+'빌드',b?fmt(b.builds)+'회':'산출 불가');line(p,u+'시간'"),
        ("line(p,'기존 결과'","line(p,'기존 대표 결과'"),("line(p,'실제 결과'","line(p,'실제 대표 결과'"),
        ("아래 기록에서","위 기록에서"),("합성 요청","🔴T3 [AI 생성] 합성 요청")]:
        assert template.count(key)==1,key
        template=template.replace(key,value)
    demo="""<details class="req" id="exhibit"><summary>예제로 이해하기 · 관람객이 없을 때도 500원일까?</summary>
<p>관람객이 있을 때만 기획전시 요금 500원을 받습니다. 두 사본 모두 관람객 한 명일 때는 맞습니다.</p>
<label>관람객 <select id="people"><option value="0">0명</option><option value="1">1명</option><option value="2">8명</option></select></label>
<div class="grid" aria-live="polite"><article>조건과 빈 경우의 값을 바꾼 사본<br><strong id="wrong"></strong></article><article>기본요금만 바꾼 사본<br><strong class="ok" id="right"></strong></article></div>
<div id="explanation"></div><small>실행판에 담은 개발 예시의 실제 출력입니다. AI 채점에는 포함하지 않았습니다.</small></details>"""
    logic="""function price(){
 const [n,a,b]=data.prices[Number($('people').value)];
 $('wrong').textContent=a+'원'; $('right').textContent=b+'원';
 $('wrong').className=a===b?'ok':'err';
 $('explanation').textContent=a===b?'관람객을 0명으로 바꿔 보세요.':'0명이어도 요금을 청구하는 첫 사본은 오답입니다.';
}
$('people').onchange=price;price();"""
    template=template.replace('<h2>요청별로',demo+'<h2>요청별로').replace('</script>',logic+"\n</script>")
    assert "function price()" in template
    return template.replace("/*RESULT*/null",payload).encode()

def check():
    with patch.multiple(viewer,t=t,OUT=OUT,VIEW=VIEW,render=render,data=data):
        main=viewer.check()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.goto(VIEW.as_uri())
        page.locator("#exhibit summary").click()
        for width in main["widths"]:
            page.set_viewport_size({"width":width,"height":900})
            for k,(n,a,b) in enumerate(data()["prices"]):
                page.select_option("#people",str(k))
                assert page.locator("#wrong").inner_text()==a+"원"
                assert page.locator("#right").inner_text()==b+"원"
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()
    return dict(main,demoChecks=6)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert render()==VIEW.read_bytes()
    else:
        doc=check()
        seal(OUT/"screen.json",doc)
        print(doc)
