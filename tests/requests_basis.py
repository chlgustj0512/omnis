"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_basis as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("녹음은 마이크 한 대당 하루마다 1010원에서 950원으로 내려 줘.",1,3,1010,950),
        single("경사는 예초할 때마다 1020ml 쓰던 걸 980ml로 낮춰 주세요.",1,2,1020,980),
        single("도착은 승객 한 명당 1030초에서 920초로 줄여 줘.",0,1,1030,920),
        single("초벌은 처음 한 번만 쓰는 양을 1040Wh에서 850Wh로 바꿔 줘.",0,0,1040,850),
        single("인문은 접수할 때마다 1050원 받던 걸 1200원으로 올려 줘.",1,2,1050,1200),
        single("전통은 악기당 조율할 때마다 1060초 걸리던 걸 900초로 줄여 주세요.",0,3,1060,900),
        single("냉장은 선반 한 개당 하루마다 1070원에서 990원으로 내려 줘.",1,3,1070,990),
        single("동편은 처음 한 번만 드는 준비 시간을 1080초에서 960초로 바꿔 주세요.",1,0,1080,960),
        single("유료는 책자 한 권당 1090원에서 1150원으로 올려 줘.",0,1,1090,1150),
        single("직행은 정비마다 1100ml에서 1000ml로 바꿔 줘.",1,2,1100,1000),
        single("예선은 선수당 점수를 1110점에서 1160점으로 올려 주세요.",1,1,1110,1160),
        single("원본보관은 한 번만 내는 기본료를 1120원에서 980원으로 낮춰 줘.",1,0,1120,980),
        dict(group="located", steps=[change("달빛::집계에서 연주자 한 명당 1130원에서 1250원으로 올려 줘.",1,1,1130,1250)]),
        dict(group="located", steps=[change("솔빛::집계에서 설치할 때마다 1140초에서 1000초로 낮춰 줘.",0,2,1140,1000)]),
        ask("발송할 때마다 1150원에서 1190원으로 인상해 줘.","ask-target"),
        ask("구외는 1160ml에서 980ml로 바꿔 줘.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
