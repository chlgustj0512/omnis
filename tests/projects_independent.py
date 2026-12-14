"""Evaluation 114. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_independent as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """공용 전용 천막수 임대일수 천막,개,tent 일,하루,day 원 견적
남쪽 북쪽 정화조수 청소횟수 정화조,개,tank 청소,회,clean ml 견적
지상 지하 승강기수 운행횟수 승강기,대,lift 운행,회,run 초 견적
여름 겨울 난방기수 가동일수 난방기,대,heater 일,하루,day Wh 견적
농장 목장 물통수 세척횟수 물통,개,can 세척,회,wash ml 견적
실내 야외 의자수 대여일수 의자,개,chair 일,하루,day 원 견적
평일 주말 기계수 정비횟수 기계,대,machine 정비,회,service 원 견적
고정 이동 무전기수 이용일수 무전기,대,radio 일,하루,day 원 견적
어린이 성인 참가자수 훈련횟수 참가자,명,trainee 훈련,회,train 점 견적
급행 일반 소포수 분류횟수 소포,개,parcel 분류,회,sort 초 견적
현장 온라인 전광판수 노출일수 전광판,개,display 일,하루,day 원 견적
서부 동부 지게차수 운반횟수 지게차,대,forklift 운반,회,carry 원 견적
대형 소형 필터수 헹굼횟수 필터,개,filter 헹굼,회,rinse ml 견적
동관 서관 책상수 배치일수 책상,개,desk 일,하루,day 원 견적
상설 특별 진열장수 전시일수 진열장,개,case 일,하루,day 원 견적
단기 장기 용기수 소독횟수 용기,개,vessel 소독,회,treat ml 견적
개인 단체 바구니수 포장횟수 바구니,개,basket 포장,회,wrap 초 견적
초급 중급 노트북수 충전횟수 노트북,대,laptop 충전,회,charge Wh 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="independent-114/"+str(i), func="산출", roles=[a+tail, b+tail],
                         names=["산들", "가람"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=1610+10*i, unit=unit, shared=i%3 != 0, allow=True, preferRight=i%2 == 0,
                         order=[[1, 2, 3, 0], [2, 0, 1, 3], [3, 1, 2, 0], [0, 3, 2, 1]][(i+1)%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[1, 3, 1, 2, 3, 1, 2, 0][(i+2)%8]))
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
