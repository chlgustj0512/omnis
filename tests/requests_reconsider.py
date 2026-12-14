"""Created after the project inventory. Only the request text goes to the reader."""
from pathlib import Path
from requests_successor import change, ask
import trial_reconsider as run


def single(*args):
    return dict(group="single", steps=[change(*args)])


def make():
    cases = [
        single("도예는 수강생당 단가를 310원에서 350원으로 올려 줘.", 1, 1, 310, 350),
        single("세미나는 강의실당 하루가 아니라 시간마다 320원에서 300원으로 내려 줘.", 0, 3, 320, 300),
        single("보관할 때 처음 한 번만 걸리는 시간을 330초에서 290초로 줄여 주세요.", 1, 0, 330, 290),
        single("직영은 청소마다 340ml 쓰던 걸 310ml로 줄여 줘.", 0, 2, 340, 310),
        single("저녁에는 조명 수와 무관하게 시간당 350Wh에서 330Wh로 바꿔 줘.", 1, 2, 350, 330),
        single("협동은 참가자마다 점수를 360점에서 375점으로 올려 줘.", 0, 1, 360, 375),
        single("직행은 자전거당 하루마다 370원에서 400원으로 바꿔 주세요.", 1, 3, 370, 400),
        single("내륙은 수거 횟수와 무관하게 택배당 380원에서 360원으로 낮춰 줘.", 0, 1, 380, 360),
        single("전시에서는 처음 한 번만 390Wh 쓰던 걸 380Wh로 줄여 주세요.", 1, 0, 390, 380),
        single("회수는 적재마다 400초 걸리던 걸 350초로 줄여 줘.", 0, 2, 400, 350),
        single("온실은 모종당 급수마다 410ml 주던 걸 430ml로 늘려 주세요.", 0, 3, 410, 430),
        single("휴일은 한 번만 받는 기본료를 420원에서 500원으로 올려 줘.", 1, 0, 420, 500),
        dict(group="located", steps=[change("두레::산정에서 서류당 430원에서 450원으로 올려 줘.", 0, 1, 430, 450)]),
        dict(group="located", steps=[change("고운::산정에서 정산마다 440원에서 400원으로 바꿔 주세요.", 1, 2, 440, 400)]),
        ask("관객당 요금을 450원에서 470원으로 바꿔 줘.", "ask-target"),
        ask("실내 점수를 460점에서 480점으로 올려 주세요.", "ask-basis"),
    ]
    return dict(projects=run.digest(run.PROJECTS), builder=run.digest(Path(__file__)), cases=cases)


if __name__ == "__main__":
    if not __debug__ or run.read(run.LOCK) != run.protocol() or run.SUITE.exists():
        raise RuntimeError("Only register new tasks against the pinned editor")
    run.driver.sealed(run.SUITE, make())
    print(run.digest(run.SUITE), len(run.data()[2]))
