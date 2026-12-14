"""Evaluation 110. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_retry_sample as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """활판 윤전 판수 인쇄횟수 판,장,plate 인쇄,회,print 원 견적
소형 대형 냉장고수 사용일수 냉장고,대,fridge 일,하루,day Wh 견적
하천 해안 시료수 분석횟수 시료,개,sample 분석,회,analysis ml 견적
초급 중급 조원수 실습시간 조원,명,member 시간,hour 원 견적
남관 북관 창문수 세척횟수 창문,개,window 세척,회,wash ml 견적
야간 주간 객실수 숙박일수 객실,실,room 일,하루,day 원 견적
직접 간접 등기구수 점등시간 등기구,개,light 시간,hour Wh 견적
북동 북서 수조수 교환횟수 수조,개,tank 교환,회,replace ml 견적
고속 일반 롤러수 가동시간 롤러,대,roller 시간,hour Wh 계산
유리 유리창 상자수 검사횟수 상자,개,box 검사,회,inspect 초 견적
전면 후면 렌즈수 촬영횟수 렌즈,개,lens 촬영,회,shot 초 예상
심야 심야특급 차량수 출동횟수 차량,대,car 출동,회,dispatch 원 견적
정면 측면 카메라수 대여일수 카메라,대,camera 일,하루,day 원 견적
국내 해외 봉투수 배송횟수 봉투,장,bag 배송,회,delivery 원 견적
단체 개인 식판수 소독횟수 식판,개,tray 소독,회,clean ml 견적
방문 대면 강사수 수업횟수 강사,명,tutor 수업,회,class 원 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="retry-sample-110/"+str(i), func="환산", roles=[a+tail, b+tail],
                         names=["가온", "누리"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=730+10*i, unit=unit, shared=i%3 != 0, allow=True, preferRight=i%2 == 1,
                         order=[[3, 1, 2, 0], [0, 3, 2, 1], [2, 0, 1, 3], [1, 2, 3, 0]][i%4],
                         shape="tier" if i%2 else "ordinary", equal=[1, 3, 2, 1, 0, 2, 0, 3][i%8]))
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
