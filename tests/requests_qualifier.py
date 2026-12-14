"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_qualifier as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("외곽은 게시 일수와 관계없이 광고판 한 개당 1410원에서 1520원으로 올려 줘.",1,1,1410,1520),
        single("노지는 모판당 살수할 때마다 1420ml 쓰던 걸 1270ml로 낮춰 주세요.",0,3,1420,1270),
        single("도심은 통과할 때마다 터널 수에 무관하게 1430초에서 1040초로 줄여 줘.",1,2,1430,1040),
        single("실습은 단말기 수와 상관없이 하루마다 1440원 받던 걸 1300원으로 내려 줘.",0,2,1440,1300),
        single("오후는 욕조 한 개당 소독 횟수와 관계없이 1450ml에서 1250ml로 바꿔 줘.",1,1,1450,1250),
        single("해변은 파라솔 한 개당 하루마다 1460원에서 1590원으로 올려 주세요.",1,3,1460,1590),
        single("돌봄은 동물 수에 관계없이 방문할 때마다 1470원에서 1400원으로 낮춰 줘.",0,2,1470,1400),
        single("영상은 조절기 한 대당 작동 일수와 상관없이 1480Wh에서 1090Wh로 낮춰 줘.",0,1,1480,1090),
        single("심화는 학생당 수업할 때마다 1490점에서 1550점으로 올려 줘.",1,3,1490,1550),
        single("정비는 점검 횟수에 무관하게 공구당 1500초에서 1320초로 줄여 주세요.",1,1,1500,1320),
        single("고급형은 하루마다 수납함 수와 관계없이 1510원에서 1800원으로 올려 줘.",1,2,1510,1800),
        single("출근은 차량 한 대당 왕복할 때마다 1520원에서 1400원으로 내려 줘.",0,3,1520,1400),
        dict(group="located", steps=[change("여울::합산에서 세정 횟수와 상관없이 유리창 한 개당 1530ml에서 1180ml로 줄여 줘.",0,1,1530,1180)]),
        dict(group="located", steps=[change("이슬::합산에서 강당 한 곳당 하루마다 1540원에서 1690원으로 올려 줘.",1,3,1540,1690)]),
        ask("사용 일수와 관계없이 측정기 한 대당 1550원에서 1300원으로 내려 줘.","ask-target"),
        ask("해안은 검사 횟수와 관계없이 1560ml에서 1370ml로 낮춰 주세요.","ask-basis"),
        ask("초록은 화단 수와 무관하게 화단당 1570ml에서 1220ml로 줄여 줘.","ask-basis"),
        ask("조립은 부품당 또는 교정할 때마다 1580초에서 1260초로 바꿔 줘.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
