"""Only user-level requests reach the model. Side and rule indices are grader-only."""
from trial_contrast import *
from requests_successor import change,ask
def single(*args):
    return dict(group="single",steps=[change(*args)])
def make():
    cases=[
        single("도매는 봉지당 단가를 123원에서 115원으로 낮춰 줘.",1,1,123,115),
        single("기초는 응시마다 점수를 130점에서 145점으로 올려 줘.",0,2,130,145),
        single("바다에서는 처음 한 번만 137원 받던 걸 150원으로 해 줘.",1,0,137,150),
        single("포장은 용기당 세척마다 144ml에서 120ml로 줄여 주세요.",0,3,144,120),
        single("가열은 모터마다 151Wh에서 155Wh로 조정해 줘.",1,1,151,155),
        single("산책은 한 번만 158점에서 160점으로 바꿔 줘.",0,0,158,160),
        single("경제는 좌석당 하루마다 165원에서 170원으로 올려 줘.",0,3,165,170),
        single("채소에는 관개마다 172ml 주던 걸 165ml로 줄여 줘.",1,2,172,165),
        single("연장은 책이 몇 권이든 하루에 179원 내던 걸 190원으로 올려 줘.",1,2,179,190),
        single("광장은 간판 한 개당 한 시간에 186Wh 쓰던 걸 160Wh로 줄여 줘.",0,3,186,160),
        single("맞춤은 처음 한 번만 193초에서 180초로 줄여 주세요.",1,0,193,180),
        single("완행은 거리와 무관하게 운반당 200원에서 230원으로 올려 줘.",0,1,200,230),
        dict(group="located",steps=[change("달빛::합산에서 배송마다 207원에서 220원으로 바꿔 줘.",0,2,207,220)]),
        dict(group="located",steps=[change("해솔::합산에서 부품당 214초에서 200초로 낮춰 주세요.",1,1,214,200)]),
        ask("품목당 비용을 221원에서 240원으로 올려 주세요.","ask-target"),
        ask("소형 요금을 228원에서 230원으로 변경해 줘.","ask-basis")]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),cases=cases)
if __name__=="__main__":
    assert __debug__ and read(LOCK)==protocol()
    driver.sealed(SUITE,make())
    print("PASS",digest(SUITE),len(data()[2]))
