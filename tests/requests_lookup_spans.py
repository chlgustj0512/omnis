"""Requests sealed after project registration, separately from the initial trial."""
from lookup_spans import *
from requests_successor import change,ask
def single(*a):
    return dict(group="single",steps=[change(*a)])
def make():
    cases=[
        single("심화는 강좌당 531원에서 550원으로 올려 줘.",1,1,531,550),
        single("직접에서는 배송마다 544원 내던 걸 510원으로 낮춰 줘.",0,2,544,510),
        single("온실에는 묘목 하나에 557ml 주던 걸 530ml로 줄여 주세요.",0,1,557,530),
        single("교외는 운행마다 570초에서 540초로 줄여 줘.",1,2,570,540),
        single("하행에서만 처음 한 번만 583점에서 600점으로 올려 줘.",1,0,583,600),
        single("냉동은 장치당 시간마다 596Wh에서 575Wh로 바꿔 줘.",1,3,596,575),
        single("동문은 하루에 차 한 대당 609원 받던 걸 650원으로 해 줘.",0,3,609,650),
        single("신속은 서류 수와 무관하게 처리당 622분에서 610분으로 변경해 줘.",0,2,622,610),
        dict(group="located",steps=[change("은하::산정에서 구간당 635m에서 640m로 늘려 줘.",0,1,635,640)]),
        ask("방마다 648분에서 630분으로 줄여 주세요.","ask-target"),
        ask("개인 요금을 661원에서 675원으로 조정해 줘.","ask-basis")]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),cases=cases)
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,make())
    with shared():print("PASS",digest(SUITE),len(t.data()[2]))
