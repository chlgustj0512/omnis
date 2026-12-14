"""Label comparison. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_labels as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """합창 기악 단원수 연습횟수 단원,명,singer 연습,회,session 원 견적
평일 주말 부스수 행사일수 부스,개,booth 일,하루,day 원 견적
중앙 외곽 정류장수 운행횟수 정류장,곳,stop 운행,회,run 초 예상
바닥 벽면 타일수 도포횟수 타일,장,tile 도포,회,coat ml 견적
순수 혼합 원료수 제조횟수 원료,개,material 제조,회,make 원 견적
오전 오후 프린터수 작동시간 프린터,대,printer 시간,hour Wh 견적
농장 창고 기기수 점검횟수 기기,대,machine 점검,회,check 초 계산
스튜디오 야외 모델수 촬영일수 모델,명,model 일,하루,day 원 견적
상온 저온 상품수 출고횟수 상품,개,product 출고,회,ship 원 견적
실습 이론 학생수 시험횟수 학생,명,student 시험,회,exam 점 견적
상행 하행 승객수 환승횟수 승객,명,rider 환승,회,transfer 원 견적
한식 양식 식기수 헹굼횟수 식기,개,dish 헹굼,회,rinse ml 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="labels-109/"+str(i), func="통산", roles=[a+tail, b+tail],
                         names=["푸른", "노을"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=520+10*i, unit=unit, shared=i%3 != 0, allow=True, preferRight=i%2 == 1,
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
