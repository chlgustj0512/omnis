"""Post-trial summaries. No inputs to the agent or scoring process."""
from decimal import Decimal as D
import json, sys
from trial_aim import OUT,LOG,SUITE,PROJECTS,LOCK,read,lines,seal,judge
from account_aim import recount

TABLE=OUT/"비용표.md"
REPORT=OUT/"comparison.json"
TITLES={"open":"위치 미지정","located":"위치 지정","ask":"질문 필요"}
ARMS={"focus":"위치 우선","split":"결과 우선"}
METRICS=dict(input="모델 입력 토큰",output="모델 출력 토큰",modelCalls="모델 호출",tools="도구 호출",
    lookups="목록·원문 조회",denied="오류·빈 후보",retries="두 번째 제안",candidate="검사한 수정안",
    builds="빌드",native="실행기 호출",ms="경과 시간(초)")
def fmt(v):
    if v is None:return "산출 불가"
    return f"{v:,.2f}".rstrip("0").rstrip(".")

def values(p,c):
    want={}
    for i,k in enumerate(judge.PUBLIC):
        for j,v in enumerate(c["wanted"]):
            if v!=p["old"] and k>=p["minimum"][j]:
                want[2*i+j+1]=str(v).lower() if type(v) is bool else v
    return want

def describe(row,log,p,c):
    want=values(p,c)
    tried=[]
    seen=False
    for n,step in enumerate(log["history"]):
        action=step["action"]
        if action.get("tool")=="seek":
            pairs=[(case,item["value"])for item in action["goals"] for case in item["cases"]]
            tried.append(bool(want) and len(pairs)==len(want) and dict(pairs)==want)
        response=step.get("response",{})
        if response.get("후보") and n<len(log["history"])-1:
            pairs=response["바뀐예시"]
            if len(pairs)==len(want) and dict(pairs)==want:seen=True
    if row["ok"] and row["group"]!="ask":assert seen
    return dict(exactGoals=any(tried),seek=len(tried),seenMatching=seen,shown=row["seen"],
                saved=row["status"]=="saved",hasList="list" in row["actions"],source="source" in row["actions"],
                staleScope=row["behavior"] and not row["scope"],limit=row["status"]=="limit",
                attempts=row["attempts"],combined=row["modes"].get("combined",0),
                firstEdit=row["first"]=="edit",firstSeek=row["first"]=="seek",noProposal=row["first"] is None)

def overview(scores):
    logs=lines(LOG)
    cases=read(SUITE)["cases"]
    projects=read(PROJECTS)["projects"]
    rows=[]
    for row,log in zip(scores["sessions"],logs,strict=True):
        i=row["case"]-1
        rows.append(dict(row,detail=describe(row,log,projects[i],cases[i])))
    summary={}
    for group,name in TITLES.items():
        pair={}
        for arm in ARMS:
            sample=[r for r in rows if r["group"]==group and r["arm"]==arm]
            out=scores["groups"][group]["arms"][arm]
            total=dict(out["totals"],candidate=sum(x["attempts"]for x in sample))
            loss=dict(out["failed"],candidate=sum(x["attempts"] for x in sample if not x["ok"]))
            accept=out["done"]
            info={k:sum(x["detail"][k]for x in sample) for k in sample[0]["detail"]}
            assert info["firstEdit"]+info["firstSeek"]+info["noProposal"]==len(sample)
            assert out["questions"]+info["limit"]+info["saved"]==len(sample)
            assert accept+out["wrong"]==info["saved"] if group!="ask" else accept<=out["questions"]
            pair[arm]=dict(total=total,loss=loss,info=info,attempts=len(sample),n=accept,
                stats=out,correctIDs=[r["case"] for r in sample if r["ok"]])
        summary[group]=pair
    return dict(summary=summary,details=[r["detail"]for r in rows])

def table(scores,report):
    msg=["# 147차 · 사용자 요청을 정확히 끝내는 데 든 비용","",
        "같은 프로젝트와 요청, 모델, 두 난수 설정, 도구 권한과 기회에서 **첫 제안을 무엇으로 시작하라고 안내할지**만 달리했다. 위치 우선은 바꿀 값의 위치를, 결과 우선은 예시별 목표를 먼저 적도록 권했다. 두 방식 모두 안내와 다른 도구를 선택할 수 있다. 처음 배정한 집단에 그대로 집계했다.","",
        "🔴T3 [AI 생성] 합성 요청 12개 × 두 설정 × 두 방식이다. 반복은 새로운 사용자가 아니다. 토큰은 로컬 모델의 실제 입력·출력 계수다. 금액은 확인 불가다. 금액·시간·호출에 임의의 환율을 붙이지 않았다. 건당 수치는 실패까지 합산한 다음 통과 건수로 나눴다. 0건이면 산출 불가다. 표에서만 소수 둘째 자리까지 반올림했다.","",
        "[판정과 원자료](scores.json) · [시도별 비용](시도기록.csv) · [상호작용](trial/trials.jsonl) · [검토 문서](../../docs/implementation/AI-EDIT-147.md)",""]
    for g,title in TITLES.items():
        pair=report["summary"][g]
        outcome=scores["groups"][g]
        unit="적절한 보류" if g=="ask" else "정확한 완료"
        msg.extend([f"## {title} · 요청 {outcome['tasks']}개, 방식별 {outcome['attemptsPerArm']}회",""])
        if g=="ask":msg+=["선택이 빠진 대상에 관해 물은 경우만 보류로 인정했다. 변경 성공에는 합치지 않는다.",""]
        msg+=["| 결과 | 위치 우선 | 결과 우선 |","|---|---:|---:|"]
        def row(label,fn):msg.append("| "+label+" | "+" | ".join(str(fn(x)) for x in pair.values())+" |")
        row(unit,lambda x:f"{x['n']}/{x['attempts']} ({fmt(x['stats']['rate']*100)}%)")
        row("두 번 모두 통과한 요청",lambda x:x["stats"]["allRepeatsCorrect"])
        row("한 번 이상 통과한 요청",lambda x:len(set(x["correctIDs"])))
        row("오저장",lambda x:x["stats"]["wrong"])
        row("질문으로 종료",lambda x:x["stats"]["questions"])
        for k,label in dict(limit="횟수 소진",hasList="목록을 본 대화",source="원문을 조회한 대화",firstEdit="첫 제안에 위치 기입",
            firstSeek="첫 제안에 예시별 목표 기입",noProposal="제안 없음",seek="목표 탐색 호출 수",combined="여러 기능을 조합한 사본 수").items():
            row(label,lambda x:x["info"][k])
        if g!="ask":
            row("정확한 공개 목표를 적은 대화",lambda x:x["info"]["exactGoals"])
            row("공개 목표에 맞는 후보를 전달받은 대화",lambda x:x["info"]["seenMatching"])
            row("동작 일치, 범위 이탈",lambda x:x["info"]["staleScope"])
        msg.extend(["",f"| 비용 | 위치 합계 | 결과 합계 | 차이 | 위치 실패분 | 결과 실패분 | 위치 {unit}당 | 결과 {unit}당 | 건당 차이 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for key,label in METRICS.items():
            unit_factor=1000 if key=="ms" else 1
            a,b=[D(str(r["total"][key]))/unit_factor for r in pair.values()]
            x,y=[D(str(r["loss"][key]))/unit_factor for r in pair.values()]
            u,v=[amount/r["n"] if r["n"] else None for r,amount in zip(pair.values(),(a,b))]
            vals=(a,b,b-a,x,y,u,v,v-u if u is not None and v is not None else None)
            msg.append("| "+label+" | "+" | ".join(fmt(z)for z in vals)+" |")
        msg+=["","차이는 결과 우선에서 위치 우선을 뺐다. 실패분은 이미 합계에 포함됐다.","",
            "| 요청 번호 | 종류 | 위치 우선 통과 | 결과 우선 통과 |","|---|---|---:|---:|"]
        for idx,c in enumerate(read(SUITE)["cases"],1):
            if c["group"]!=g:continue
            kind={"integer":"정수","text":"글자","boolean":"판정"}[read(PROJECTS)["projects"][idx-1]["kind"]]
            row(f"{idx} | {kind}",lambda x:str(x["correctIDs"].count(idx))+"/2")
        msg+=[""]
    msg+=["## 어디까지 셌나","",
          "1. 최초 요청을 처리하기 시작해 최종 검사와 원본 확인을 마친 시점까지의 시간이다. 모델 미리 불러오기, 평가 자료 제작, 실험 후 재생·집계 시간은 별도다. 로컬 컴퓨터의 다른 작업도 시간에 영향을 줄 수 있다.",
          "2. 모델이 매번 본 대화 이력과 도구 응답은 서버가 반환한 입력 계수에 따른다. 명령 형식 전송을 포함한 요청 바이트는 개별 기록에 남겼다. 서버가 집계하지 않은 별도 내부 연산·전력·금액은 확인할 수 없다.",
          "3. 도구 호출은 잘못된 명령을 포함한 응답 한 차례다. 빌드는 원본 예시 실행 한 번, 사본 비교마다 두 번, 저장 후 검증용 빌드 한 번으로 센다. 실행기 호출에는 사본 생성과 검증도 포함한다. 서로 겹치므로 더하지 않는다.",
          "4. 재시도는 같은 대화의 두 번째 제안이다. 오류·빈 후보에는 도구가 거절한 요청과 제시할 안이 없는 응답이 포함된다. 마지막 차례의 미리보기는 모델에 다시 전달되지 않는다. 실제로 전달된 후보의 공개 결과만 사후 대조했다.",
          "5. CSV의 기존은 위치 우선, 후보는 결과 우선이다. 비용을 옴니스의 분수 연산과 별도 합계로 대조했다. 복수 해법·범위에 대한 최종 판정은 사본 검증 결과에만 따른다.",""]
    return "\n".join(msg).encode()

def check(record=False):
    scores=recount()
    assert read(OUT/"scores.json")==scores
    report=overview(scores)
    out=table(scores,report)
    if record:
        seal(REPORT,report)
        if not TABLE.exists():TABLE.write_bytes(out)
    assert read(REPORT)==report and TABLE.read_bytes()==out
    return report
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report=check("--record" in sys.argv)
    for k,pair in report["summary"].items():
        print(k,[(a,r["n"],r["attempts"],r["info"])for a,r in pair.items()])
