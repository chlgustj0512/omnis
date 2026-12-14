"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_quote as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("재배는 묘목 한 그루당 하루마다 1210ml에서 1090ml로 줄여 줘.",0,3,1210,1090),
        single("수조는 교환할 때마다 1220초 걸리던 걸 1100초로 줄여 주세요.",1,2,1220,1100),
        single("새벽은 바구니 한 개당 1230원 받던 걸 1300원으로 올려 줘.",1,1,1230,1300),
        single("나무는 패널당 가공할 때마다 1240Wh 쓰던 걸 1190Wh로 낮춰 주세요.",0,3,1240,1190),
        single("공연후에는 한 번만 내는 기본료를 1250원에서 1320원으로 올려 줘.",1,0,1250,1320),
        single("특별은 화분 한 개당 1260ml에서 1020ml로 내려 줘.",1,1,1260,1020),
        single("야간은 조명 한 개당 하루마다 1270Wh에서 1050Wh로 낮춰 주세요.",1,3,1270,1050),
        single("건물은 처음 한 번만 드는 준비 시간을 1280초에서 950초로 바꿔 줘.",0,0,1280,950),
        single("실내는 탁자당 세척할 때마다 1290ml에서 1150ml로 줄여 줘.",0,3,1290,1150),
        single("정기는 운행할 때마다 1300원에서 1450원으로 올려 주세요.",0,2,1300,1450),
        single("중급은 조원당 점수를 1310점에서 1400점으로 높여 줘.",1,1,1310,1400),
        single("근거리는 적재마다 1320초에서 1110초로 낮춰 줘.",1,2,1320,1110),
        dict(group="located", steps=[change("별솔::산출에서 객실 한 실당 하루마다 1330원에서 1500원으로 올려 줘.",1,3,1330,1500)]),
        dict(group="located", steps=[change("은솔::산출에서 충전할 때마다 1340Wh에서 1250Wh로 낮춰 줘.",0,2,1340,1250)]),
        ask("세척할 때마다 1350ml에서 1020ml로 바꿔 줘.","ask-target"),
        ask("운영은 1360원에서 1500원으로 올려 줘.","ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
