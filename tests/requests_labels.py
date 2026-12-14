"""Requests for the already registered projects."""
from pathlib import Path
from requests_successor import change, ask
import trial_labels as trial


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("기악은 단원당 비용을 520원에서 600원으로 올려 줘.", 1, 1, 520, 600),
        single("평일은 부스당 하루마다 530원에서 500원으로 낮춰 주세요.", 0, 3, 530, 500),
        single("외곽은 운행마다 540초 걸리던 걸 510초로 줄여 줘.", 1, 2, 540, 510),
        single("벽면은 타일마다 550ml 쓰던 걸 490ml로 바꿔 줘.", 1, 1, 550, 490),
        single("순수는 처음 한 번만 560원 받던 걸 540원으로 바꿔 주세요.", 0, 0, 560, 540),
        single("오전은 시간당 전력량을 570Wh에서 510Wh로 낮춰 줘.", 0, 2, 570, 510),
        single("농장은 한 번만 580초에서 530초로 줄여 줘.", 0, 0, 580, 530),
        single("야외는 모델당 하루마다 590원에서 650원으로 올려 줘.", 1, 3, 590, 650),
        dict(group="located", steps=[change("노을::통산에서 상품당 600원에서 630원으로 올려 주세요.", 1, 1, 600, 630)]),
        dict(group="located", steps=[change("푸른::통산에서 시험마다 610점에서 580점으로 바꿔 줘.", 0, 2, 610, 580)]),
        ask("승객당 요금을 620원에서 640원으로 변경해 줘.", "ask-target"),
        ask("한식은 630ml에서 610ml로 줄여 주세요.", "ask-basis"),
    ]
    return dict(projects=trial.digest(trial.PROJECTS), builder=trial.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or trial.read(trial.LOCK) != trial.protocol() or trial.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    trial.driver.sealed(trial.SUITE, make())
    print(trial.digest(trial.SUITE))
