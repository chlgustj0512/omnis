"""Evaluation 112. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_quote as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """재배 수확 묘목수 관리일수 묘목,그루,tree 일,하루,day ml 견적
연못 수조 필터수 교환횟수 필터,개,filter 교환,회,replace 초 견적
저녁 새벽 바구니수 수거횟수 바구니,개,basket 수거,회,pick 원 견적
나무 금속 패널수 가공횟수 패널,장,panel 가공,회,cut Wh 계산
공연 공연후 의상수 대여일수 의상,벌,costume 일,하루,day 원 견적
일반 특별 화분수 급수횟수 화분,개,pot 급수,회,water ml 견적
주간 야간 조명수 점등일수 조명,개,lamp 일,하루,day Wh 견적
건물 공원 화단수 점검횟수 화단,곳,bed 점검,회,check 초 예상
실내 실외 탁자수 세척횟수 탁자,개,table 세척,회,wash ml 견적
정기 임시 노선수 운행횟수 노선,개,line 운행,회,run 원 견적
초급 중급 조원수 발표횟수 조원,명,member 발표,회,talk 점 견적
원거리 근거리 상자수 적재횟수 상자,개,box 적재,회,load 초 견적
봄철 겨울철 객실수 이용일수 객실,실,room 일,하루,day 원 견적
입구 출구 기기수 충전횟수 기기,대,device 충전,회,charge Wh 견적
지상 지하 구획수 세척횟수 구획,곳,section 세척,회,wash ml 견적
운영 예비 장비수 대여일수 장비,대,equipment 일,하루,day 원 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="quote-112/"+str(i), func="산출", roles=[a+tail, b+tail],
                         names=["은솔", "별솔"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=1210+10*i, unit=unit, shared=i%3 != 1, allow=True, preferRight=i%2 == 0,
                         order=[[0, 3, 2, 1], [1, 2, 3, 0], [2, 0, 1, 3], [3, 1, 2, 0]][i%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[3, 2, 1, 3, 2, 1, 0, 2][i%8]))
    return rows


if __name__ == "__main__":
    if not __debug__ or read(trial.LOCK) != trial.protocol() or trial.SUITE.exists() or trial.PROJECTS.exists():
        raise RuntimeError("Expected a fresh locked comparison")
    rows = configs()
    for i, c in enumerate(rows):
        p = trial.BASE / str(i)
        with patch.multiple(prior.prev, EXE=EXE, lib=lib):
            prior.prev.prepare(p, c)
        with patch.object(prior.successor_lab, "EXE", EXE):
            c["setup"] = prior.old.registration(p, c)
        c["files"] = prior.signature(p)
        print(i, c["amount"], c["unit"], flush=True)
    driver.sealed(trial.PROJECTS, dict(protocol=digest(trial.LOCK), builder=digest(Path(__file__)), projects=rows))
