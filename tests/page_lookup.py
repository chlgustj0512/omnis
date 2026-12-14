"""Reuse the offline evidence viewer and its narrow/wide browser checks."""
from unittest.mock import patch
import json,sys
import page_scalar as viewer
import trial_lookup as t
from trial_lookup import OUT,read,seal

VIEW=OUT/"OMNIS_조회와수정.html"

def data():
    with patch.multiple(viewer,t=t,OUT=OUT):
        model=viewer.data()
    projects=read(t.PROJECTS)["projects"]
    audit=read(OUT/"diagnosis.json")
    events={(r["case"],r["arm"],r["seed"]):r for r in audit["events"]}
    for task,p in zip(model["tasks"],projects,strict=True):
        task["scope"]+=" 두 기능 모두 "+p["shared"]+"::바탕을 씁니다."
        for r in task["runs"]:
            ev=events[task["case"],r["arm"],r["seed"]]
            r["changed"]=" · ".join(ev["changed"]) or "없음"
            if ev["status"]=="rightOutputWrongSite":
                r["changed"]+=" (겉보기 결과는 맞지만 지정한 칸과 다름)"
            ready=False
            for step in r["history"]:
                step["수정선택지"]="표시" if ready or r["arm"]=="focus" else "숨김"
                ready=ready or "값목록" in step.get("response",{})
    return model

def render():
    text=viewer.TEMPLATE.read_text("utf8")
    for a,b in [
        ("2-3-1-138","2-3-1-139"),
        ("사용처와 변경 결과","조회 순서와 변경 결과"),
        ("어느 기능을 바꿨을까?","먼저 찾아보면 더 정확히 고칠까?"),
        ("한쪽은 값부터 보여 주고, 다른 쪽은 그 값을 쓰는 기능과 원래 출력도 첫 목록에 붙였습니다. 두 방식 모두 추가 조회가 가능합니다.",
         "두 방식에 같은 사용처와 원래 출력을 보여 줬습니다. 후보 방식은 실제 목록을 받을 때까지 수정 선택지를 숨겼습니다. 두 방식 모두 조회 전에는 저장할 수 없습니다."),
        ("· 합성 요청","· 🔴T3 [AI 생성] 합성 요청"),
        ("간결한 목록","기존 · 처음부터 수정 표시"),
        ("사용처 포함","후보 · 목록을 본 뒤 수정 표시"),
        ("질문의 구체성은 아래 기록에서 확인하세요.","기존 방식에서 한 차례 테마 번호를 요청했으나 번호와 테마의 대응을 안내하지 않았습니다. 사용자에게 주간과 야간 중 어느 쪽인지 물은 사례는 없었습니다."),
        ("보류당 ","질문 1회당 "),
        ("이 결과는 수정 성공에 포함하지 않습니다.","변경 성공과 별도로 저장 없이 질문한 횟수를 셉니다. 유일한 질문은 테마 번호를 요구했으나 프로젝트에 그 번호가 없습니다."),
        ("if(row.path)make(p,'p',row.path);",
         "if(row.path){make(p,'p',row.path);line(p,'바뀐 기능',row.changed)}"),
        ("line(p,'경과 시간',sec(s.ms));","line(p,'경과 시간',sec(s.ms));line(p,'전송한 요청 전체',fmt(row.requestBytes)+'바이트');"),
        ("line(p,u+'도구 호출'", "line(p,u+'모델 호출',b?fmt(b.modelCalls)+'회':'산출 불가');line(p,u+'도구 호출'"),
        ("line(d,n+' 도구 / 빌드'", "line(d,n+' 거절 / 재시도',x.denied+' / '+x.retries);line(d,n+' 도구 / 빌드'"),
        ("/*RESULT*/null",json.dumps(data(),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c"))
    ]:
        assert text.count(a)==1,a
        text=text.replace(a,b)
    return text.encode()

def check():
    with patch.multiple(viewer,VIEW=VIEW,render=render,t=t,OUT=OUT):
        return viewer.check()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert render()==VIEW.read_bytes()
    elif "--screen" in sys.argv:
        result=check()
        target=OUT/"screen.json"
        if not target.exists():seal(target,result)
        assert result==read(target)
        print(result)
    else:raise ValueError("choose --screen or --render")
