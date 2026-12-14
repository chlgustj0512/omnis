"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_names as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("오른쪽은 분사 횟수에 상관없이 노즐 한 개당 1810ml에서 1580ml로 줄여 줘.",1,1,1810,1580),
        single("산지쪽은 채반 수와 관계없이 하루마다 1820원에서 2090원으로 올려 줘.",0,2,1820,2090),
        single("동쪽은 진열대당 하루마다 1830원에서 2160원으로 올려 주세요.",0,3,1830,2160),
        single("본점은 배송할 때마다 배달원 수에 무관하게 1840원에서 2200원으로 올려 줘.",1,2,1840,2200),
        single("안쪽은 수조 수와 상관없이 소독할 때마다 1850ml에서 1530ml로 줄여 줘.",1,2,1850,1530),
        single("서문쪽은 보관함 한 개당 하루마다 1860원에서 1700원으로 바꿔 줘.",1,3,1860,1700),
        single("위쪽은 램프당 가동 일수와 관계없이 1870Wh에서 1520Wh로 낮춰 주세요.",0,1,1870,1520),
        single("직영은 정비 횟수와 상관없이 압축기 한 대당 1880초에서 1640초로 줄여 줘.",0,1,1880,1640),
        single("뒤쪽은 좌석 한 개당 하루마다 1890원에서 2050원으로 올려 줘.",1,3,1890,2050),
        single("공항쪽은 운반차 수와 관계없이 이동할 때마다 1900원에서 1680원으로 내려 줘.",0,2,1900,1680),
        single("남동쪽은 가동 횟수에 무관하게 분수대당 1910ml에서 1730ml로 줄여 주세요.",0,1,1910,1730),
        single("방문객은 사물함당 하루마다 1920원에서 2000원으로 올려 줘.",1,3,1920,2000),
        dict(group="located", steps=[change("해솔::계수합에서 세척 횟수와 관계없이 거울 한 개당 1930ml에서 1470ml로 낮춰 줘.",0,1,1930,1470)]),
        dict(group="located", steps=[change("노을::계수합에서 교재당 수업할 때마다 1940원에서 2220원으로 올려 줘.",1,3,1940,2220)]),
        ask("정문쪽은 바퀴당 교체할 때마다 1950초에서 1820초로 바꿔 줘.","ask-target"),
        ask("창고쪽은 팔레트 수와 관계없이 하루마다 1960원에서 2010원으로 올려 줘.","ask-target"),
        ask("설치 일수와 상관없이 안내판당 1970원에서 1590원으로 낮춰 주세요.","ask-target"),
        ask("야간은 점검 횟수와 관계없이 1980초에서 1760초로 줄여 줘.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
