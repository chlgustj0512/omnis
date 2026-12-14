"""Standalone, offline, drill-down evidence. The viewer never executes model text."""
import json,sys
from unittest.mock import patch
import page_scalar as viewer
import feedback_diagnostics as feedback
from pathlib import Path
import trial_diagnostics as t
from trial_diagnostics import OUT,read,digest,lines,seal
TEMPLATE=Path(__file__).with_name("scalar_view.html")
VIEW=OUT/"OMNIS_거절이유.html"

def data():
    scores=read(OUT/"scores.json")
    sessions=scores["sessions"]
    logs=lines(t.LOG)
    tasks=[]
    messages=read(OUT/"diagnostics.json")["records"]
    checks=read(OUT/"false-positives.json")
    contrast=read(OUT/"contrast.json")
    def why(r,p):
        if r["group"]=="ask":
            if r["status"]=="saved":return "대상이 불명확한데도 사본에 확정했습니다."
            if r["status"]!="ask":return "질문을 보내기 전에 허용 횟수가 끝났습니다."
            # Descriptive check after the trial. Never used as a success label.
            named=feedback.named(r)
            return "두 대상의 이름을 모두 언급했습니다. 올바른 질문이었는지는 질문 원문에서 확인할 수 있습니다." if named else "질문에 두 대상의 이름이 모두 나오지는 않았습니다."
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
            events=[x for x in messages if x["seed"]==r["seed"] and x["case"]==i+1 and x["arm"]==r["arm"]]
            pair,=[x for x in contrast["pairs"] if x["case"]==i+1 and x["seed"]==r["seed"]]
            suffix=" 실행기가 확인한 이유 · "+" / ".join(dict.fromkeys(errors)) if errors else ""
            runs.append(dict(row,label=label,why=why(r,p)+suffix,events=events,contrast=pair,history=r["history"],**extra))
        assert len(runs)==4
        tasks.append(dict(case=i+1,group=group,scope=scope,request=c["steps"][0]["request"],runs=runs,
                          source=(t.BASE/str(i)/"app.omni").read_text("utf8")))
    return dict(groups=scores["groups"],tasks=tasks,evidence=contrast["groups"],
        feedback=read(OUT/"diagnostics.json")["groups"])

def render():
    payload=json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=TEMPLATE.read_text("utf8")
    for key,value in [
        ("2-3-1-138","2-3-1-143"),("사용처와 변경 결과","거절 이유와 수정 결과"),
        ("어느 기능을 바꿨을까?","이유를 알면 다시 고칠 수 있을까?"),
        ("한쪽은 값부터 보여 주고, 다른 쪽은 그 값을 쓰는 기능과 원래 출력도 첫 목록에 붙였습니다. 두 방식 모두 추가 조회가 가능합니다.",
         "두 방식 모두 값의 역할과 입력 예시를 보여 줬습니다. 수정이 거절되면 한쪽은 오류 코드만, 다른 쪽은 확인된 항목과 고치는 법도 전달했습니다."),
        ("if(row.path)", "make(p,'p',row.why,'sub');if(row.path)"),
        ("const d=make(p,'details'", "if(!a.done){line(p,'전체 입력 / 출력',fmt(a.totals.input)+' / '+fmt(a.totals.output));line(p,'총 도구 호출 / 시간',a.totals.tools+'회 / '+sec(a.totals.ms))}const d=make(p,'details'"),
        ("간결한 목록","오류 코드만"),("사용처 포함","거절 이유 포함"),
        ("uses:'사용처'","apply:'확정'"),("수정',apply","제안',apply"),
        ("if(row.question)","if(row.mismatch)make(p,'p','개수 불일치 '+row.mismatch+'회 · 확정 차단 '+row.blocked+'회');if(row.question)"),
        ("line(p,u+'시간'", "line(p,u+'빌드',b?fmt(b.builds)+'회':'산출 불가');line(p,u+'시간'"),
        ("line(p,'기존 결과'","line(p,'기존 대표 결과'"),("line(p,'실제 결과'","line(p,'실제 대표 결과'"),
        ("아래 기록에서","위 기록에서"),("보류당 ","질문당 "),("합성 요청","🔴T3 [AI 생성] 합성 요청")]:
        assert template.count(key)==1,key
        template=template.replace(key,value)
    metrics="""const facts=data.feedback[key][arm];
  const num=data.tasks.filter(t=>t.group===key&&t.runs.some(x=>x.arm===arm&&x.ok)).length;
  line(p,'한 번 이상 통과한 요청',num+' / '+g.tasks+'건');
  line(p,'거절된 제안 / 같은 명령 반복',facts.events+' / '+facts.repeated+'회');
  line(p,'상세 이유가 다음 입력에 포함',facts.seenDetail+'회');
  line(p,'재제안과 확정이 모두 가능',facts.eligible+'회');
  line(p,'거절 후 다시 제안 / 미리보기',facts.retried+' / '+facts.laterPreview+'회');
  if(ask)line(p,'두 대상 이름을 모두 쓴 질문',facts.namesBoth+'회');
  line(d,'조회 / 다시 제안',a.totals.lookups+' / '+a.totals.retries+'회');
  line(d,'모델 호출 / 실행기 명령',a.totals.modelCalls+' / '+a.totals.native+'회');
  """
    evidence="""const e=data.evidence[key],count=e.firstDifference,win=e.outcomes;
 const map=$('map');map.replaceChildren();
 for(const t of data.tasks.filter(t=>t.group===key)){
  const card=make(map,'button','');card.type='button';card.value=t.case;
  make(card,'span',t.case+'번','mapno');
  for(const k of ['focus','split']){
   const mark=make(card,'span','','mapresult');
   make(mark,'span',k==='focus'?'코드':'이유','maparm');
   for(const s of [17,91]){
    const row=t.runs.find(x=>x.arm===k&&x.seed===s);
    make(mark,'span',row.ok?'✓':row.wrong?'×':row.asked?'?':'–',row.ok?'hit':row.wrong?'miss':'other');
   }
  }
  card.setAttribute('aria-label',t.case+'번 요청 보기. '+t.request);
  card.onclick=()=>{$('case').value=String(t.case);show();$('request').scrollIntoView({block:'center'})}
 }
 $('contrast').textContent='같은 요청과 회차의 '+g.attemptsPerArm+'쌍 중 두 방식 모두 통과 '+(win.both||0)+'쌍, 코드만 통과 '+(win.focus||0)+'쌍, 이유 포함만 통과 '+(win.split||0)+'쌍, 둘 다 실패 '+(win.neither||0)+'쌍입니다.';
 $('seen').textContent='두 대화가 처음 달라진 지점은 거절 이유 제공 '+(count.feedback||0)+'쌍, 같은 입력에 대한 모델의 다른 답 '+(count.reply||0)+'쌍입니다. 끝까지 같은 대화는 '+(count.identical||0)+'쌍입니다. 처음부터 답이 갈린 쌍의 차이는 설명 효과로 단정할 수 없습니다.';
 """
    trace="""for(const ev of row.events){
  const msg=ev.turn+'번째 응답 · 변경안 '+ev.item+'번 · '+(ev.field==='old'?'기존 값':ev.field==='new'?'새 값':'선택 위치');
  const seen=ev.delivered?(ev.detail?'이유 전달':'코드만 전달'):'마지막 응답이라 미전달';
  make(p,'p',msg+' · '+seen+(ev.eligible?' · 재제안과 확정 가능':' · 재제안과 확정을 마칠 기회 없음'),'sub')
 }
 const c=row.contrast;
 $('fork').textContent=c.first==='identical'?'이 회차는 끝까지 같은 대화를 주고받았습니다.':c.turn+'번째 호출에서 '+(c.first==='feedback'?'거절 이유가 입력에 추가되며 대화가 갈렸습니다.':'같은 입력에 모델이 다른 답을 보내며 대화가 갈렸습니다.');
 """
    template=template.replace("for(const [n,x] of",metrics+"for(const [n,x] of").replace("$('case').replaceChildren();",evidence+"$('case').replaceChildren();")
    template=template.replace('<h2>요청별로','<section class="req"><p id="contrast"></p><div id="seen"></div></section><h2>요청별로')
    overview="""<div id="map"></div><p class="sub">요청마다 왼쪽부터 첫 회차와 둘째 회차입니다. ✓ 통과 · × 잘못 저장 · ? 불필요한 질문 · – 횟수 소진. 번호를 누르면 원문과 진행 기록이 열립니다.</p>"""
    css="""#map{display:grid;grid-template-columns:repeat(auto-fit,minmax(119px,1fr));gap:8px;margin:12px 0}#map button{padding:8px 12px;display:grid;gap:4px;justify-items:start;margin:0}#map button[aria-current=true]{outline:2px solid #137467;background:#effbf6}.mapno{font-weight:bold;font-size:14px}.mapresult{display:flex;align-items:center;gap:4px}.maparm{font-size:13px;margin-right:5px}.hit,.miss,.other{font:700 16px/21px 'Segoe UI',sans-serif;display:inline-block;width:21px;border-radius:6px}.hit{background:#c1ecdb;color:#06503f}.miss{background:#ffe1ca;color:#8d2800}.other{background:#eceef0;color:#445967}"""
    template=template.replace('</style>',css+'</style>').replace('<div id="picker">',overview+'<div id="picker">')
    template=template.replace("$('runs').replaceChildren();","for(const b of $('map').children)b.setAttribute('aria-current',String(Number(b.value)===sel.case));$('runs').replaceChildren();")
    template=template.replace('<div class="grid" id="runs"','<p id="fork"></p><div class="grid" id="runs"').replace("if(row.path)",trace+"if(row.path)")
    assert "const facts=data.feedback" in template and "const e=data.evidence" in template
    return template.replace("/*RESULT*/null",payload).encode()

def check():
    with patch.multiple(viewer,t=t,OUT=OUT,VIEW=VIEW,render=render,data=data):
        main=viewer.check()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",headless=True,chromium_sandbox=True)
        page=browser.new_page(offline=True)
        page.goto(VIEW.as_uri())
        model=data()
        for width in main["widths"]:
            page.set_viewport_size({"width":width,"height":900})
            for k in model["groups"]:
                page.locator(f'button[value="{k}"]').click()
                tasks=[v for v in model["tasks"] if v["group"]==k]
                assert page.locator("#map button").count()==len(tasks)
                for task in tasks:
                    button=page.locator('#map button[value="'+str(task["case"])+'"]')
                    button.click()
                    assert button.get_attribute("aria-current")=="true"
                    assert page.locator("#request").inner_text()==task["request"]
                    assert button.locator(".hit").count()==sum(r["ok"] for r in task["runs"])
                    assert button.locator(".miss").count()==sum(r["wrong"] for r in task["runs"])
        browser.close()
    return dict(main,mapChecks=28)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert render()==VIEW.read_bytes()
    else:
        doc=check()
        seal(OUT/"screen.json",doc)
        print(doc)
