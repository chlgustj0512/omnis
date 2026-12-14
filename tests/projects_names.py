"""Evaluation 115. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_names as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """왼쪽 오른쪽 노즐수 분사횟수 노즐,개,nozzle 분사,회,spray ml 견적
산지 평지 채반수 건조일수 채반,개,tray 일,하루,day 원 견적
동쪽 서쪽 진열대수 진열일수 진열대,개,rack 일,하루,day 원 견적
지점 본점 배달원수 배송횟수 배달원,명,courier 배송,회,ship 원 견적
바깥쪽 안쪽 수조수 소독횟수 수조,개,bath 소독,회,clean ml 견적
동문 서문 보관함수 사용일수 보관함,개,locker 일,하루,day 원 견적
위쪽 아래쪽 램프수 가동일수 램프,개,lamp 일,하루,day Wh 견적
직영 위탁 압축기수 정비횟수 압축기,대,pump 정비,회,repair 초 견적
앞쪽 뒤쪽 좌석수 배정일수 좌석,개,seat 일,하루,day 원 견적
공항 항구 운반차수 이동횟수 운반차,대,cart 이동,회,move 원 견적
남동쪽 북서쪽 분수대수 가동횟수 분수대,개,fountain 가동,회,operate ml 견적
직원 방문객 사물함수 보관일수 사물함,개,box 일,하루,day 원 견적
안쪽 바깥쪽 거울수 세척횟수 거울,개,mirror 세척,회,wash ml 견적
실습 이론 교재수 수업횟수 교재,권,book 수업,회,class 원 견적
정문 정문쪽 바퀴수 교체횟수 바퀴,개,wheel 교체,회,change 초 견적
창고쪽 창고 팔레트수 적재일수 팔레트,개,pallet 일,하루,day 원 견적
북문 남문 안내판수 설치일수 안내판,개,sign 일,하루,day 원 견적
주간 야간 케이블수 점검횟수 케이블,개,cable 점검,회,test 초 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="names-115/"+str(i), func="계수합", roles=[a+tail, b+tail],
                         names=["해솔", "노을"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=1810+10*i, unit=unit, shared=i%3 != 0, allow=True, preferRight=i%2 == 0,
                         order=[[1, 2, 3, 0], [2, 0, 1, 3], [3, 1, 2, 0], [0, 3, 2, 1]][(i+3)%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[1, 3, 1, 2, 3, 1, 2, 0][(i+3)%8]))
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
