"""Human-readable accounting. Totals are recomputed from sessions, including failed work."""
from decimal import Decimal,ROUND_HALF_UP
import sys
from trial_route import OUT,read

FILE=OUT/"비용표.md"
KEYS=dict(input="입력 토큰",output="출력 토큰",modelCalls="모델 호출",tools="도구 호출",
    lookups="조회",retries="편집 재시도",denied="거절",builds="빌드",native="실행기 호출",ms="시간(초)")

def amount(x):
    if x is None:return "산출 불가"
    n=x.quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
    return f"{int(n):,}" if n==int(n) else f"{n:,.2f}"

def render():
    s=read(OUT/"scores.json");contrast=read(OUT/"contrast.json");holds=read(OUT/"holds.json")["byArm"]
    lines=["# 146차 실험 · 정확한 완료와 비용","",
        "같은 요청과 난수 설정에서 기존 목록과 문장별 실행 경로를 추가한 목록을 비교했다. "
        "정확한 완료 한 건당 비용에는 실패와 재시도도 포함한다. 경로 조회를 위한 추가 빌드와 실행기 호출은 각 항목에 포함했다. 단위가 다른 행은 더하지 않는다. "
        "금액은 확인 불가다. 마지막에 보이는 수치만 소수 둘째 자리로 반올림한다.","",
        "🔴T3 [AI 생성] 합성 요청 14개를 두 번씩 두 방식으로 실행했다. 56회는 서로 독립된 사용자 56명이 아니다. "
        "[개별 행](시도기록.csv) · [호출 기록](trial/trials.jsonl) · [상세 결과](../../docs/implementation/AI-EDIT-146.md)",""]
    for g,label in (("open","위치 미지정"),("located","위치 지정"),("ask","질문 필요")):
        lines.extend(["## "+label,""])
        groups=s["groups"][g]["arms"]
        arm_names=("focus","split")
        subset=[[r for r in s["sessions"] if r["arm"]==a and r["group"]==g]for a in arm_names]
        n=len(subset[0])
        assert n==len(subset[1])
        assert all(groups[a]["count"]==n for a in arm_names)
        if g=="ask":
            lines.append("적절한 질문은 변경 완료와 분리한다. 질문 집단은 총량만 표시한다.")
            lines.extend(["","| 판정 | 기존 목록 | 경로 표시 |","|---|---:|---:|"])
            for k,name in [("targeted","누락된 선택 질문"),("otherQuestion","그 밖의 질문"),("premature","임의 저장"),("limit","횟수 소진")]:
                lines.append(f'| {name} | {holds["focus"][k]} | {holds["split"][k]} |')
        else:
            done=[sum(r["status"]=="saved" and r["scope"] and r["behavior"] for r in rows) for rows in subset]
            assert done==[groups[a]["done"] for a in arm_names]
            lines.extend(["| 결과 | 기존 목록 | 경로 표시 |","|---|---:|---:|",
              f"| 정확한 완료 | {done[0]}/{n} | {done[1]}/{n} |",
              f'| 정확한 완료율 | {amount(Decimal(100)*done[0]/n)}% | {amount(Decimal(100)*done[1]/n)}% |'])
            for k,name in [("wrong","잘못 저장"),("questions","불필요한 질문")]:
                lines.append(f'| {name} | {groups["focus"][k]} | {groups["split"][k]} |')
            for k,name in [("lists","목록을 조회한 시도"),("delivered","경로를 받은 시도"),("builds","경로 추가 빌드"),("edited","수정을 제안한 시도")]:
                a=contrast["actions"][g]
                lines.append(f'| {name} | {a["focus"][k]} | {a["split"][k]} |')
        tail=" 기존 목록 완료당 | 경로 표시 완료당 | 완료당 차이 |" if g!="ask" else ""
        lines.extend(["","| 측정 항목 | 기존 목록 총량 | 경로 표시 총량 | 총량 차이 |"+tail,"|---|"+("---:|"*(6 if tail else 3))])
        for k,name in KEYS.items():
            raw=[sum(Decimal(str(r["stats"][k])) for r in rows) for rows in subset]
            assert raw==[Decimal(str(groups[a]["totals"][k])) for a in arm_names]
            values=[v/(1000 if k=="ms" else 1) for v in raw]
            columns=[*values,values[1]-values[0]]
            if g!="ask":
                per=[v/d if d else None for v,d in zip(values,done)]
                columns.extend([*per,per[1]-per[0] if all(done) else None])
            lines.append("| "+name+" | "+" | ".join(map(amount,columns))+" |")
        lines.extend(["","차이는 경로 표시 총량 또는 완료당 비용에서 기존 목록의 대응값을 뺀 값이다.",""])
    return "\n".join(lines).encode()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=render()
    if "--record" in sys.argv and not FILE.exists():FILE.write_bytes(doc)
    assert FILE.read_bytes()==doc
    print("PASS",len(doc))
