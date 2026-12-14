"""Render portable cost tables and a record inspector. No private input files in the published viewer."""
from fractions import Fraction
import json,sys
from trial_where import OUT,HERE,SUITE,BASE,LOG,LOCK,read,digest,lines,seal
from verify_shared import audit
from ledger_aim import METRICS,TITLES

ARMS={"focus":"예시 번호","split":"기능과 조건"}
TABLE=OUT/"비용표.md"
VIEW=OUT/"OMNIS_조건선택.html"
TEMPLATE=HERE/"where_view.html"
def show(v):
    if v is None:return "산출 불가"
    return f"{v:,.2f}".rstrip("0").rstrip(".")
def take(p,key,mode):
    div=1000 if key=="ms" else 1
    if mode=="each":
        if not p["done"]:return None
        div*=p["done"]
    return float(Fraction(str(p["failed" if mode=="failed" else "totals"][key]))/div)

def portable():
    summary=audit(OUT)
    scores=read(OUT/"scores.json")
    detail=read(OUT/"review.json")
    assert detail["scores"]==digest(OUT/"scores.json") and detail["log"]==digest(LOG)
    records=[]
    for s,r,a in zip(scores["sessions"],lines(LOG),detail["rows"],strict=True):
        assert (s["case"],s["arm"],s["seed"])==(a["case"],a["arm"],a["seed"])
        actions=[]
        for step in r["history"]:
            answer=step.get("response",{})
            response={k:answer[k] for k in ("error","선택예시","검토수","후보","바뀐예시") if k in answer}
            actions.append(dict(command=step["action"],result=response))
        records.append(dict(s,steps=actions,exposure=a))
    for g in TITLES:
        for arm in ARMS:
            stats=detail["summary"][g][arm]["scores"]
            assert stats==scores["groups"][g]["arms"][arm]
            successes=[s for s in records if s["group"]==g and s["arm"]==arm]
            for key,rows in (("totals",successes),("failed",[s for s in successes if not s["ok"]])):
                stats[key]["candidate"]=sum(s["attempts"]for s in rows)
    return dict(groups=TITLES,arms=ARMS,cost=METRICS,records=records,summary=detail["summary"],
        prior=read(OUT/"overlap.json")["repeatedShapes"],metrics=summary,model=read(LOCK)["model"])

def markdown(data):
    msg=["# 148차 · 예시 번호와 기능·조건 입력 비교","",
         "[실험 계획](../../docs/implementation/WHERE-PLAN.md) · [대화별 화면](OMNIS_조건선택.html) · [시도별 집계](시도기록.csv) · [분수로 계산한 비용](scores.json)","",
         "🔴T3 [AI 생성] 합성 요청 12개, 같은 로컬 모델과 두 난수 설정에서 형식만 바꿔 비교한 48회다. 독립된 사용자 48명의 기록으로 해석할 수 없다. 두 방식 모두 직접 편집, 공개 예시와 원문 조회, 질문, 후보 확정을 지원한다.","",
         "건당 비용은 그 집단에서 실패와 재시도를 포함한 전체 비용을 통과 건수로 나눴다. 0건이면 산출 불가다. 금액은 확인할 수 없다. 항목 사이에는 중복이 있어 더하지 않는다. 차이는 기능과 조건에서 예시 번호를 뺐고, 마지막 표시만 반올림했다.",""]
    for g,title in TITLES.items():
        pair=data["summary"][g]
        unit="적절한 보류" if g=="ask" else "정확한 완료"
        msg+=[f"## {title}","","| 판정 | 예시 번호 | 기능과 조건 |","|---|---:|---:|"]
        def row(text,fn):msg.append("| "+text+" | "+" | ".join(str(fn(p,p["scores"]))for p in pair.values())+" |")
        row(unit,lambda p,s:f"{s['done']}/{s['count']} ({show(s['rate']*100)}%)")
        row("두 번 모두 통과한 요청",lambda p,s:s["allRepeatsCorrect"])
        row("잘못 저장",lambda p,s:s["wrong"])
        row("질문으로 종료",lambda p,s:s["questions"])
        row("횟수 소진",lambda p,s:s["count"]-s["wrong"]-s["questions"]-(s["done"] if g!="ask" else 0))
        row("목록을 받은 대화",lambda p,s:p["menu"])
        row("탐색으로 첫 제안을 한 대화",lambda p,s:p["first"])
        row("목표 탐색을 한 대화",lambda p,s:p["tried"])
        row("목표 탐색 호출 수",lambda p,s:p["goals"])
        if g!="ask":
            row("공개 입력·결과를 모두 맞힌 탐색 호출",lambda p,s:p["exact"])
            row("공개 입력·결과를 모두 맞힌 대화",lambda p,s:p["anyExact"])
            row("목표 탐색의 사본으로 완료",lambda p,s:p["viaSeek"])
            row("직접 편집의 사본으로 완료",lambda p,s:p["viaEdit"])
        msg+=["",f"| 비용 | 번호 합계 | 조건 합계 | 차이 | 번호 실패분 | 조건 실패분 | 번호 {unit}당 | 조건 {unit}당 | 건당 차이 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for k,label in METRICS.items():
            def choose(mode):return [take(x["scores"],k,mode)for x in pair.values()]
            a,b=choose("totals")
            l,r=choose("each")
            items=(a,b,b-a,*choose("failed"),l,r,r-l if l is not None and r is not None else None)
            msg.append("| "+label+" | "+" | ".join(map(show,items))+" |")
        msg+=["","실패분은 총량에 포함된다. 질문 필요 집단의 보류는 변경 성공률과 분리했다.","",
              "| 요청 | 번호 1회 | 조건 1회 | 번호 2회 | 조건 2회 |","|---|---|---|---|---|"]
        for i,c in enumerate(read(SUITE)["cases"],1):
            if c["group"]!=g:continue
            labels=[]
            for seed in (17,91):
                for arm in ARMS:
                    s,=[x for x in data["records"] if (x["case"],x["seed"],x["arm"])==(i,seed,arm)]
                    labels.append(("적절한 보류" if g=="ask" else "완료") if s["ok"] else
                                  "오저장" if s["wrong"] else "질문" if s["asked"] else "소진")
            msg.append(f"| {i} | "+" | ".join(labels)+" |")
        msg+=[""]
    msg+=["## 집계 범위","",
      "- 시도별 집계의 기존은 예시 번호, 후보는 기능과 조건이다. 최초 요청 처리부터 원본과 최종 사본 검증이 끝난 시점까지다. 모델 사전 로딩과 실험 뒤의 재생·사후 검사는 별도다.",
      "- 입력·출력 토큰은 서버 계수, 도구 호출은 형식 오류도 포함한 대화 차례, 재시도는 두 번째 제안이다. 빌드는 원본 예시 실행 1회, 사본 비교마다 2회, 최종 저장 뒤 1회다. 실행기 호출에는 조건 계산도 포함한다. 다른 로컬 작업의 영향을 받으므로 시간만으로 속도 개선을 단정할 수 없다.",
      "- 공개 입력·결과를 맞혔다는 뜻은 목표가 바꿀 행과 새 값을 정확히 지정했다는 것이다. 최종 완료에는 사본 저장, 비공개 입력과 변경 범위 검증도 필요하다. 직접 편집으로 완료한 대화에는 먼저 탐색도 시도한 경우가 포함된다.",
      "- 조건식의 의미는 공개 입력에서 검사했다. 같은 공개 행을 고르는 서로 다른 식이 다른 입력에서도 동등하다고 보장하지 않는다. 정수 하나를 받는 기능과 값 교체에 한정한 시험이다.",""]
    return "\n".join(msg).encode()

def render(data):
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*DATA*/null")==1
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    return template.replace("/*DATA*/null",payload).encode()

def check(record=False):
    data=portable()
    for file,payload in [(TABLE,markdown(data)),(VIEW,render(data))]:
        if record and not file.exists():file.write_bytes(payload)
        assert file.read_bytes()==payload
    return data

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    print(data["metrics"])
