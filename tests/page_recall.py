"""Drill down to actual delivery, not merely a UI option or a source call."""
from html import escape
from unittest.mock import patch
from types import SimpleNamespace
import sys
import trial_recall as t
import page_clauses as page
from page_guide import card as original

VIEW=t.OUT/"OMNIS_후보재확인.html"
INTRO=page.INTRO.split("<header>")[0]+"""<header><div>
<small>OMNIS　 /　 AI 편집 122　 /　 로컬 실험</small>
<h1>원문 뒤에 후보를 다시 보여 주면<br>정확한 수정이 늘어날까?</h1>
<p>두 방식 모두 원문을 자유롭게 열 수 있습니다. 후보를 다시 보여 주는 방식은 원문 끝에 앞서 찾은 곳과 현재 값, 연결된 공개 함수를 덧붙입니다. 실제로 다음 모델 입력에 들어갔는지까지 확인했습니다.</p></div></header>
<main><nav><a href="#open">직접 찾기</a><a href="#located">위치 지정</a><a href="#ask">되묻기</a></nav>"""


def render():
    report=t.read(t.OUT/"analysis.json")
    sessions={(s["case"],s["seed"],s["arm"]):s for s in report["sessions"]}
    def card(label,r):
        text=original(label,r)
        if r["arm"]=="focus":
            return text
        s=sessions[r["project"]+1,r["seed"],r["arm"]]
        if not s["delivered"]:
            message="추가 근거 전달 없음"
        else:
            blocks=[]
            for j in s["delivered"]:
                facts=r["turns"][j-1]["result"]["앞서확인한후보"]
                details=" · ".join(f'{x["target"]} {x["함수"]} {x["values"]} → {x["연결된공개함수"]}' for x in facts)
                blocks.append(f'{j+1}번째 입력에 포함<br>'+escape(details))
            message="<br>".join(blocks)
        return text.replace("</article>",'<p><small>'+message+'</small></p></article>')
    with patch.multiple(page,t=t,INTRO=INTRO,LABELS=["기존","재표시"],card=card):
        raw=page.render().decode()
    assert raw.count("<th>앞뒤 해석</th>")==5
    parts=raw.replace("<th>앞뒤 해석</th>","<th>재표시</th>").split("</table>")
    assert len(parts)==6
    for j,key in [(0,"open"),(2,"located"),(4,"ask")]:
        for k,label in [("read","원문 조회한 경우"),("received","근거가 전달된 경우")]:
            vals=[report["byArm"][key+"/"+a][k] for a in t.ARMS]
            parts[j]+=f"<tr><td>{label}</td><td>{vals[0]}회</td><td>{vals[1]}회</td></tr>"
    raw="</table>".join(parts)
    return raw.encode()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--screen" in sys.argv:
        import screen_clauses as screen
        config=SimpleNamespace(**vars(t))
        config.ROOT=t.ROOT/"build/recall-report"
        (config.ROOT/"build/clauses").mkdir(exist_ok=True,parents=True)
        with patch.multiple(screen,t=config,VIEW=VIEW):
            screen.check()
    else:
        data=render()
        if not VIEW.exists():
            VIEW.write_bytes(data)
        assert data==VIEW.read_bytes()
        print(t.digest(VIEW))
