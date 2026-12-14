"""New linked projects for the frozen protocol. No tasks or labels are loaded."""
from pathlib import Path
from unittest.mock import patch
import trial_reconsider as run
from trial_reconsider import prior, digest, driver, read

CATALOG = """목공 도예 수강생수 강의횟수 수강생,명,student 강의,회,lesson 원
세미나 워크숍 강의실수 사용시간 강의실,실,room 시간,hour 원
진열 보관 상자수 입고횟수 상자,개,box 입고,회,arrival 초
직영 위탁 매대수 청소횟수 매대,개,stand 청소,회,clean ml
새벽 저녁 조명수 운영시간 조명,개,lamp 시간,hour Wh
협동 개인 참가자수 경기횟수 참가자,명,player 경기,회,match 점
순환 직행 자전거수 대여일수 자전거,대,bike 일,하루,day 원
내륙 섬 택배수 수거횟수 택배,개,parcel 수거,회,visit 원
공연 전시 스피커수 재생시간 스피커,대,speaker 시간,hour Wh
회수 발송 팔레트수 적재횟수 팔레트,장,pallet 적재,회,load 초
온실 노지 모종수 급수횟수 모종,개,seedling 급수,회,water ml
주중 휴일 텐트수 숙박일수 텐트,동,tent 일,하루,day 원
일반 긴급 서류수 심사횟수 서류,건,form 심사,회,review 원
신규 정기 결제수 정산횟수 결제,건,sale 정산,회,close 원
소극장 대극장 관객수 공연횟수 관객,명,guest 공연,회,show 원
실내 실외 트랙수 주행횟수 트랙,개,track 주행,회,ride 점"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit = line.split()
        rows.append(dict(uid="reconsider-108/" + str(i), func="산정", roles=[a+"견적", b+"견적"],
                         names=["두레", "고운"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=310+10*i, unit=unit, shared=i%3 != 1, allow=True, preferRight=i%2 == 0,
                         order=[[2, 0, 1, 3], [3, 1, 2, 0], [1, 2, 3, 0], [0, 3, 2, 1]][i%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[1, 3, 0, 2, 2, 0, 3, 1][i%8]))
    return rows


def lib(c, j, values):
    x, y = c["axes"]
    numbers = iter(values)
    k = {}
    for key in c["order"]:
        pieces = [str(next(numbers)) for _ in range(prior.prev.prev.terms(c)[key])]
        k[key] = pieces[0] if len(pieces) == 1 else f"({pieces[0]}+{pieces[1]}-{pieces[2]})"
    assert next(numbers, None) is None
    expr = {
        2: f"({y}*{k[2]}+{k[0]})+{x}*({k[1]}+{k[3]}*{y})",
        3: f"{x}*({y}*{k[3]}+{k[1]})+({k[2]}*{y}+{k[0]})",
        1: f"({x}*{k[1]}+{y}*({k[2]}+{x}*{k[3]}))+{k[0]}",
        0: f"{k[0]}+(({x}*{k[3]}+{k[2]})*{y}+{x}*{k[1]})",
    }[c["order"][0]]
    rows = [f"1 함수 {c['func']} 모듈:규정 범위:공개", f"1-1 입력 {x} 종류:정수", f"1-2 입력 {y} 종류:정수",
            "1-3 출력 정수", "1-4 상수 중간합 값:" + expr]
    if c["shape"] == "tier":
        rows += [f"1-5 조건 값:{x}>0", "1-5-1 참일때", "1-5-1-1 반환 중간합+7",
                 "1-5-2 거짓일때", "1-5-2-1 반환 중간합"]
    else:
        rows.append("1-5 반환 중간합")
    if not j and c["shared"]:
        rows.extend(["", "2 함수 공통 모듈:규정 범위:공개", "2-1 입력 값 종류:정수", "2-2 출력 정수",
                     f"2-3 반환 값+{c['amount']}"])
    return prior.prev.last.pin("\n".join(rows), c["uid"]+"/"+str(j), 1, True).encode()


if __name__ == "__main__":
    if not __debug__ or read(run.LOCK) != run.protocol() or run.SUITE.exists() or run.PROJECTS.exists():
        raise RuntimeError("Expected a fresh locked trial")
    rows = configs()
    for i, c in enumerate(rows):
        p = run.BASE / str(i)
        with patch.multiple(prior.prev, EXE=run.EXE, lib=lib):
            prior.prev.prepare(p, c)
        with patch.object(prior.successor_lab, "EXE", run.EXE):
            c["setup"] = prior.old.registration(p, c)
        c["files"] = prior.signature(p)
        print(i, c["amount"], c["unit"], flush=True)
    driver.sealed(run.PROJECTS, dict(protocol=digest(run.LOCK), builder=digest(Path(__file__)), projects=rows))
