"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_retry_sample as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("윤전은 판 한 장당 730원에서 700원으로 내려 주세요.",1,1,730,700),
        single("소형은 냉장고 한 대당 하루마다 740Wh 쓰던 걸 680Wh로 바꿔 줘.",0,3,740,680),
        single("하천은 분석할 때마다 750ml에서 710ml로 줄여 줘.",0,2,750,710),
        single("중급은 처음 한 번만 받는 금액을 760원에서 850원으로 올려 주세요.",1,0,760,850),
        single("북관은 창문당 세척할 때마다 770ml에서 720ml로 바꿔 줘.",1,3,770,720),
        single("야간은 객실 하나당 780원에서 890원으로 올려 줘.",0,1,780,890),
        single("간접은 시간당 전력량을 790Wh에서 750Wh로 낮춰 줘.",1,2,790,750),
        single("북동은 처음 한 번만 넣는 양을 800ml에서 860ml로 바꿔 줘.",0,0,800,860),
        single("고속은 롤러 한 대당 810Wh에서 720Wh로 줄여 주세요.",0,1,810,720),
        single("유리창은 검사할 때마다 820초 걸리던 걸 760초로 줄여 줘.",1,2,820,760),
        single("후면은 한 번만 드는 준비 시간을 830초에서 800초로 조정해 줘.",1,0,830,800),
        single("심야는 차량당 출동할 때마다 840원에서 900원으로 올려 줘.",0,3,840,900),
        dict(group="located", steps=[change("가온::환산에서 카메라당 850원에서 810원으로 내려 주세요.",0,1,850,810)]),
        dict(group="located", steps=[change("누리::환산에서 배송마다 860원에서 920원으로 올려 줘.",1,2,860,920)]),
        ask("식판당 소독액을 870ml에서 880ml로 바꿔 줘.","ask-target"),
        ask("방문은 880원에서 860원으로 내리자.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
