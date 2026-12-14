"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_independent as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("공용은 임대 일수와 관계없이 천막 한 개당 1610원에서 1760원으로 올려 줘.",0,1,1610,1760),
        single("북쪽은 청소할 때마다 정화조 수와 상관없이 1620ml에서 1360ml로 줄여 주세요.",1,2,1620,1360),
        single("지상은 승강기 한 대당 운행할 때마다 1630초에서 1120초로 바꿔 줘.",0,3,1630,1120),
        single("겨울은 난방기 수에 무관하게 하루마다 1640Wh 쓰던 걸 1480Wh로 낮춰 줘.",1,2,1640,1480),
        single("농장은 물통 한 개당 세척 횟수와 상관없이 1650ml에서 1400ml로 줄여 줘.",0,1,1650,1400),
        single("야외는 의자당 하루마다 1660원 받던 걸 1800원으로 올려 줘.",1,3,1660,1800),
        single("주말은 기계 수와 관계없이 정비할 때마다 1670원에서 1900원으로 올려 주세요.",1,2,1670,1900),
        single("고정은 무전기 한 대당 이용 일수에 관계없이 1680원에서 1550원으로 바꿔 줘.",0,1,1680,1550),
        single("성인은 참가자당 훈련할 때마다 1690점 주던 걸 2000점으로 올려 줘.",1,3,1690,2000),
        single("급행은 분류 횟수에 무관하게 소포당 1700초에서 1320초로 줄여 줘.",0,1,1700,1320),
        single("현장은 하루마다 전광판 수와 상관없이 1710원에서 1950원으로 올려 주세요.",0,2,1710,1950),
        single("동부는 지게차 한 대당 운반할 때마다 1720원에서 1510원으로 낮춰 줘.",1,3,1720,1510),
        dict(group="located", steps=[change("가람::산출에서 헹굼 횟수와 관계없이 필터 한 개당 1730ml에서 1460ml로 줄여 줘.",1,1,1730,1460)]),
        dict(group="located", steps=[change("산들::산출에서 책상당 하루마다 1740원에서 1830원으로 올려 줘.",0,3,1740,1830)]),
        ask("전시 일수와 상관없이 진열장 한 개당 1750원에서 1500원으로 바꿔 줘.","ask-target"),
        ask("장기는 소독 횟수와 무관하게 1760ml에서 1320ml로 줄여 줘.","ask-basis"),
        ask("개인은 바구니 수와 관계없이 바구니당 1770초에서 1200초로 줄여 줘.","ask-basis"),
        ask("중급은 노트북당 또는 충전할 때마다 1780Wh에서 1350Wh로 낮춰 줘.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
