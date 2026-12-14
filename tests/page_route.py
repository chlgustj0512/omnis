"""Use the previous trial viewer with trace-specific exposure and paired cost accounting."""
from pathlib import Path
import sys,json
from unittest.mock import patch
import trial_route as t
import page_side as base
from delivery_route import corrected
from trial_route import OUT,ROOT,digest,read,seal

VIEW=OUT/"OMNIS_경로실험.html"
SCREEN=ROOT/"build/route146"

def replace(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)

def render():
    with patch.multiple(base,t=t,OUT=OUT):
        data=base.data()
    counts={(x["case"],x["seed"],x["arm"]):x["tracesDelivered"] for x in corrected()["sessions"]}
    for task in data["tasks"]:
        for row in task["runs"]:row["tracesDelivered"]=counts[row["case"],row["seed"],row["arm"]]
    data["reads"]=read(OUT/"contrast.json")["actions"]
    html=base.TEMPLATE.read_text("utf8")
    for old,new in [
        ("미리보기와 정확한 완료","실행 경로와 정확한 완료"),
        ("2-3-1-144","2-3-1-146"),
        ("AI가 부탁한 곳을 정확히 고쳤을까?","실행 경로로 고칠 곳을 찾았을까?"),
        ("같은 입력 예시를 두 방식으로 보여 줬습니다. 기존 방식은 바뀐 예시와 유지된 예시를 나눴고, 후보는 기능별로 입력과 변경 전후를 나란히 보여 줬습니다.",
         "모델이 목록을 열면 후보 방식에만 어느 입력에서 각 문장이 실행됐는지 표시했습니다. 위치를 직접 찾아야 하는 과제가 주 평가입니다."),
        ("focus:'변경과 유지로 구분',split:'기능별로 묶기'","focus:'기존 목록',split:'목록과 실행 경로'"),
        ("if(row.progress)line", "line(p,'경로 추가 실행 / 모델에 전달',row.traceRuns+'회 / '+row.tracesDelivered+'회');if(row.progress)line"),
        ("미리보기 '+(marks.preview", "경로 표시 '+(marks.visits"),
        ("const d=make(p,'details','');make(d,'summary',ask?", """
  const reads=data.reads[key][arm];
  line(p,'실행 경로를 받은 시도',reads.delivered+' / '+a.count+'회');
  line(p,'경로 추가 빌드',reads.builds+'회');
  const d=make(p,'details','');make(d,'summary',ask?"""),
        (
        "$('legend').textContent='기존과 후보의", """
 const costs=make($('evidence'),'details','');
 make(costs,'summary','처음 달라진 지점별 전체 입력 토큰');
 for(const [k,label] of Object.entries({visits:'경로 표시',reply:'같은 입력에 다른 답',identical:'끝까지 같음'})){
   const x=data.evidence[key].partition[k];
   line(costs,label+' '+x.focus.count+'쌍',fmt(x.focus.input)+' → '+fmt(x.split.input))
 }
 make(costs,'p','기존 → 후보 순서입니다. 대화가 먼저 달라진 경우의 비용까지 표시 자체의 효과로 판단할 수 없습니다.');
 $('legend').textContent='기존과 후보의"""),
        ("/*RESULT*/null",json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c"))]:
        html=replace(html,old,new)
    return html.encode()

def check(screens=False):
    (SCREEN/"build/sidework").mkdir(exist_ok=True,parents=True)
    with patch.multiple(base,t=t,ROOT=SCREEN,OUT=OUT,VIEW=VIEW,render=render):
        return base.check(screens)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--render" in sys.argv:
        if not VIEW.exists():VIEW.write_bytes(render())
        assert VIEW.read_bytes()==render()
    else:
        doc=check("--screens" in sys.argv)
        path=OUT/"screen.json"
        if "--record" in sys.argv and not path.exists():seal(path,doc)
        assert read(path)==doc
        print("PASS",doc)
