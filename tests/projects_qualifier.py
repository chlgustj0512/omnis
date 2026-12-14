"""Evaluation 113. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_qualifier as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """중앙 외곽 광고판수 게시일수 광고판,개,board 일,하루,day 원 견적
노지 비닐 모판수 살수횟수 모판,장,tray 살수,회,spray ml 견적
근교 도심 터널수 통과횟수 터널,곳,tunnel 통과,회,pass 초 견적
실습 강의 단말기수 사용일수 단말기,대,terminal 일,하루,day 원 견적
오전 오후 욕조수 소독횟수 욕조,개,tub 소독,회,disinfect ml 견적
계곡 해변 파라솔수 대여일수 파라솔,개,parasol 일,하루,day 원 견적
돌봄 진료 동물수 방문횟수 동물,마리,animal 방문,회,visit 원 견적
영상 음향 조절기수 작동일수 조절기,대,controller 일,하루,day Wh 견적
입문 심화 학생수 수업횟수 학생,명,student 수업,회,lesson 점 견적
수리 정비 공구수 점검횟수 공구,개,tool 점검,회,inspect 초 견적
기본형 고급형 수납함수 보관일수 수납함,개,bin 일,하루,day 원 견적
출근 퇴근 차량수 왕복횟수 차량,대,car 왕복,회,trip 원 견적
전면 후면 유리창수 세정횟수 유리창,개,window 세정,회,wash ml 견적
본관 별관 강당수 이용일수 강당,곳,hall 일,하루,day 원 견적
정식 임시 측정기수 사용일수 측정기,대,meter 일,하루,day 원 견적
해안 내륙 검체수 검사횟수 검체,개,sample 검사,회,test ml 견적
초록 보라 화단수 관수횟수 화단,곳,plot 관수,회,water ml 견적
제작 조립 부품수 교정횟수 부품,개,part 교정,회,adjust 초 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="qualifier-113/"+str(i), func="합산", roles=[a+tail, b+tail],
                         names=["여울", "이슬"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=1410+10*i, unit=unit, shared=i%3 != 0, allow=True, preferRight=i%2 == 0,
                         order=[[1, 2, 3, 0], [2, 0, 1, 3], [3, 1, 2, 0], [0, 3, 2, 1]][i%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[1, 3, 1, 2, 3, 1, 2, 0][i%8]))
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
