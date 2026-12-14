"""User-facing text only. Expected scope and behavioral deltas stay in the grader."""
from trial_spans import *
from requests_successor import change,ask

def single(*a):
    return dict(group="single",steps=[change(*a)])
def make():
    tasks=[
        single("외곽은 구역당 거리를 362m에서 350m로 줄여 줘.",1,1,362,350),
        single("일반에서는 봉투 한 장당 373원 내던 걸 380원으로 올려 줘.",0,1,373,380),
        single("나무에는 모종 하나에 384ml 주던 걸 360ml로 줄여 주세요.",1,1,384,360),
        single("차량은 경유마다 시간을 395분에서 390분으로 바꿔 줘.",1,2,395,390),
        single("강의는 교재당 인원마다 406원에서 415원으로 변경해 줘.",0,3,406,415),
        single("절전 쪽은 한 번만 417Wh에서 397Wh로 낮춰 주세요.",1,0,417,397),
        single("연습에서만 시합 횟수와 상관없이 표적당 428점에서 430점으로 올려 줘.",0,1,428,430),
        single("저속은 충전 1회에 걸리는 시간을 439초 대신 420초로 맞춰 줘.",0,2,439,420),
        dict(group="located",steps=[change("등대::환산에서 하루마다 요금을 450원에서 470원으로 올려 줘.",1,2,450,470)]),
        ask("화단마다 461ml에서 480ml로 늘려 줘.","ask-target"),
        ask("기업 요금을 472원에서 460원으로 내려 주세요.","ask-basis")]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),cases=tasks)
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,make())
    print("PASS",digest(SUITE),len(data()[2]))
