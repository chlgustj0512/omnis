"""Fresh user-level requests authored after program and vocabulary registration."""
from trial_phrases import *
from requests_successor import change,ask
def single(item):
    return dict(group="single",steps=[item])
def chain(first,second):
    return dict(group="chain",steps=[first,second])
def make():
    tasks=[
        single(change("오후에는 화분 하나에 201ml 주던 걸 185ml로 줄여 줘.",1,1,201,185)),
        single(change("장기는 1박 늘 때마다 209원 받던 걸 223원으로 해 줘.",1,2,209,223)),
        single(change("바닥은 블록당 도색마다 217초에서 208초로 줄여 주세요.",0,3,217,208)),
        single(change("유선은 처음 한 번만 225Wh에서 216Wh로 바꿔 줘.",0,0,225,216)),
        single(change("자동은 장당 단가를 233원에서 239원으로 올려 줘.",1,1,233,239)),
        single(change("본선은 시도 수와 무관하게 고리당 241점에서 246점으로 높여 줘.",0,1,241,246)),
        single(change("곡선은 한 바퀴에 249m 대신 264m씩 움직이게 해 줘.",1,1,249,264)),
        single(change("정밀은 per chip 검사당 257ms에서 250ms로 낮춰 줘.",1,3,257,250)),
        chain(change("동편은 하루마다 비용을 265원에서 272원으로 고쳐 줘.",0,2,265,272),
              change("동편은 1일 추가될 때마다 272원 받던 걸 270원으로 해 줘.",0,2,272,270)),
        chain(change("현대는 동작 하나에 273초 대신 252초만 걸리게 해 줘.",1,1,273,252),
              change("민속은 한 번만 273초에서 263초로 내려 줘.",0,0,273,263)),
        chain(change("해상은 운송당 시간마다 거리를 281km에서 307km로 바꿔 줘.",1,3,281,307),
              change("육상은 시간당 281km에서 288km로 변경해 줘.",0,2,281,288)),
        dict(group="located",steps=[change("아지랑이::모으기에서 참여자마다 289점에서 294점으로 올려 줘.",0,2,289,294)]),
        ask("조각마다 점수를 297점에서 304점으로 올려 주세요.","ask-target"),
        ask("해설 요금을 305원에서 320원으로 고쳐 줘.","ask-basis")]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),cases=tasks)
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,make())
    print("PASS",digest(SUITE),len(data()[2]))
