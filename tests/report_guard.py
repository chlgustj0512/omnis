"""Build a self-contained comparison from the sealed sessions and receipt checks."""
from unittest.mock import patch
import json
import re
import sys
import report_where as prior
from trial_guard import OUT,SUITE,BASE,LOCK,LOG,lines,read,digest,seal

VIEW = OUT/"OMNIS_유지조건.html"
TABLE = OUT/"비용표.md"
ARMS = {"focus":"기존","split":"유지 조건"}


def portable():
    with patch.multiple(prior,OUT=OUT,SUITE=SUITE,BASE=BASE,LOCK=LOCK,LOG=LOG,ARMS=ARMS):
        data = prior.portable()
    for session,r in zip(data["records"],lines(LOG),strict=True):
        for step,entry in zip(session["steps"],r["history"],strict=True):
            reply = entry.get("response",{})
            if "유지예시" in reply:
                step["result"]["유지예시"] = reply["유지예시"]
    return data


def markdown(data):
    with patch.multiple(prior,SUITE=SUITE,ARMS=ARMS):
        base = prior.markdown(data).decode()
    body = base[base.index("## "):]
    body = body.replace("예시 번호","기존").replace("기능과 조건","유지 조건")
    body = body.replace("| 번호 ","| 기존 ").replace("| 조건 ","| 유지 조건 ")
    body = body.replace("기존은 기존, 후보는 유지 조건이다","기존은 148차 조건 선택, 후보는 유지 조건이다")
    body = body.replace("목표가 바꿀 행과 새 값을 정확히 지정했다는 것이다.",
                        "현재값과 같은 항목을 뺀 나머지 변경 행과 새 값이 정확했다는 것이다. 거절된 호출도 포함한다.")
    sections = body.split("## ")
    for n,g in enumerate(data["groups"],1):
        pair = data["summary"][g]
        extra = []
        for k,title in (("mixed","변경과 유지를 함께 요청한 호출"),("accepted","분리 후 후보 목록까지 반환한 호출"),
                        ("guarded","유지 조건을 적용한 사본"),("passedGuarded","그중 정확한 완료")):
            extra.append(f"| {title} | {pair['focus'][k]} | {pair['split'][k]} |")
        sections[n] = sections[n].replace("\n\n| 비용 |","\n"+"\n".join(extra)+"\n\n| 비용 |")
    top = """# 149차 · 바꿀 값과 그대로 둘 값을 함께 보냈을 때

[실험 계획](../../docs/implementation/GUARD-PLAN.md) · [대화별 화면](OMNIS_유지조건.html) · [시도별 집계](시도기록.csv) · [정확한 분수](scores.json)

🔴T3 [AI 생성] 합성 요청 12개를 로컬 모델 한 개로 각 방식에서 두 번씩 실행했다. 두 방식 모두 같은 안내와 권한으로 조건을 선택한다. 기존 방식은 현재값이 섞이면 거절하고, 후보 방식은 섞인 현재값을 고정해 이후 제안과 대조한다.

건당 비용은 각 집단의 모든 실패와 재시도를 합친 뒤 통과한 횟수로 나눴다. 통과가 없으면 산출 불가다. 차이는 유지 조건에서 기존 방식을 뺀 값이다. 마지막 표시만 반올림했다. 실제 금액은 확인 불가다.

"""
    result = top+"## ".join(sections)
    assert result.count("변경과 유지를 함께 요청한 호출")==3 and "예시 번호" not in result
    return result.encode()


def render(data):
    # Adapt the static parts of the previous inspector before inserting any event data.
    base = prior.TEMPLATE.read_text("utf8")
    template = base.replace("2-3-1-148","2-3-1-149").replace("예시 번호와 조건 입력","변경과 유지")
    template = re.sub(r"<h1>.*?</h1>\n<p>.*?</p>", """<h1>그대로 둘 값도 말하면 더 잘 고칠까?</h1>
<p>“테라스는 500원으로 바꾸고 실내는 계속 무료로 해 줘.” 실내가 이미 무료일 때 <b>기존 방식</b>은 두 값을 함께 받으면 제안을 거절합니다. <b>유지 조건</b>은 실내가 그대로인지도 검사합니다. 두 방식에 같은 안내문을 줬습니다.</p>""",template,count=1)
    template = template.replace("예시 번호</th><th>기능과 조건","기존</th><th>유지 조건")
    template = template.replace("0·1·3·5와 비공개 입력 −1·2·4·6·8","0·1·2·3·4·5와 비공개 입력 −1·6·8·21")
    template = template.replace("if(rep.후보)write", """if(rep.유지예시)write(li,'small','변경을 막은 예시 '+rep.유지예시.join(', '));
   if(rep.바뀐예시)write(li,'small','바뀐 예시 '+rep.바뀐예시.map(v=>v[0]).join(', '));
   if(rep.후보)write""")
    template = template.replace("if(!ask)write(card,'p','목표 탐색 '", """write(card,'p','변경과 유지를 함께 요청한 호출 '+x.mixed+'회 · 분리 후 후보 목록을 받은 호출 '+x.accepted+'회','dim');
  if(!ask)write(card,'p','목표 탐색 '""")
    assert "148" not in template and "예시 번호" not in template
    assert template.count("/*DATA*/null")==1
    payload = json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    return template.replace("/*DATA*/null",payload).encode()


def check(record=False):
    data = portable()
    for file,payload in ((TABLE,markdown(data)),(VIEW,render(data))):
        if record and not file.exists(): file.write_bytes(payload)
        assert file.read_bytes()==payload
    return data


def display():
    import display_where as edge
    # Separate screenshots from the previous trial.
    with patch.multiple(edge,ROOT=OUT,VIEW=VIEW,OUT=OUT,check=check):
        result = edge.inspect()
    seal(OUT/"display.json",result)
    return result


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    if "--display" in sys.argv: print(display())
    else: print(check("--record" in sys.argv)["metrics"])
