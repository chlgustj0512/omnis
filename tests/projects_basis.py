"""Evaluation 111. New inventory, no access to task text or expected edits."""
from pathlib import Path
from unittest.mock import patch

import trial_basis as trial
from projects_reconsider import lib
from trial_reconsider import prior, digest, driver, read, EXE

CATALOG = """방송 녹음 마이크수 대여일수 마이크,대,mic 일,하루,day 원 견적
평지 경사 구역수 예초횟수 구역,곳,zone 예초,회,mow ml 견적
도착 출발 승객수 이동횟수 승객,명,guest 이동,회,ride 초 견적
초벌 재벌 도자기수 소성횟수 도자기,개,piece 소성,회,fire Wh 계산
과학 인문 연구실수 접수횟수 연구실,실,lab 접수,회,submit 원 견적
전통 현대 악기수 조율횟수 악기,대,instrument 조율,회,tune 초 견적
건조 냉장 선반수 보관일수 선반,개,shelf 일,하루,day 원 견적
서편 동편 전시대수 교체횟수 전시대,대,stand 교체,회,swap 초 예상
유료 무료 책자수 인쇄횟수 책자,권,book 인쇄,회,print 원 견적
완행 직행 자전거수 정비횟수 자전거,대,bike 정비,회,service ml 견적
본선 예선 선수수 경기횟수 선수,명,player 경기,회,match 점 견적
원본 원본보관 문서수 복사횟수 문서,장,document 복사,회,copy 원 견적
개인 공동 연주자수 연습일수 연주자,명,musician 일,하루,day 원 견적
주차 출차 표지판수 설치횟수 표지판,개,sign 설치,회,install 초 견적
소포 특송 물품수 발송횟수 물품,개,item 발송,회,send 원 견적
구내 구외 좌석수 청소횟수 좌석,개,seat 청소,회,clean ml 견적"""


def configs():
    rows = []
    for i, line in enumerate(CATALOG.splitlines()):
        a, b, x, y, s, t, unit, tail = line.split()
        rows.append(dict(uid="basis-111/"+str(i), func="집계", roles=[a+tail, b+tail],
                         names=["솔빛", "달빛"], axes=[x, y], labels=[s.split(","), t.split(",")],
                         amount=1010+10*i, unit=unit, shared=i%3 != 2, allow=True, preferRight=i%2 == 0,
                         order=[[3, 1, 2, 0], [0, 3, 2, 1], [2, 0, 1, 3], [1, 2, 3, 0]][i%4],
                         shape="tier" if (i//2)%2 else "ordinary", equal=[3, 0, 1, 2, 2, 0, 3, 1][i%8]))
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
