"""New instructions authored only after the app and library snapshots."""
from trial_intent import *
PIN="f71d16bf0d70228ccaa90edcad77a894c69072c546c2de22d7fa0e0aac27e65d"
DATA=[
("open","실외 코트 빌릴 때 개수랑 상관없이 시간당 붙는 금액을 38원에서 42원으로 올려 줘.",1,2,42,None),
("open","원격 점검은 기기나 날짜에 관계없이 딱 한 번 청구하는 53원을 50원으로 낮춰 줘.",0,0,50,None),
("open","근해 운항은 선박 한 척이 하루 항해할 때마다 지급하는 72원을 80원으로 올려 주세요.",0,3,80,None),
("open","실전에서 적중할 때마다 받는 점수를 18점에서 20점으로 올리자. 오래 살아남든 금방 끝나든 같아야 해.",1,1,20,None),
("open","아침 식판당 가격을 68원에서 64원으로 내려 줘. 몇 명이 먹는지는 관계없어.",0,1,64,None),
("open","개인 고객에게 처음 한 번만 청구하는 비용을 47원에서 41원으로 내려 줘.",1,0,41,None),
("open","특송 쪽은 무게와 무관하게 봉투를 하나 보낼 때마다 내는 32원을 36원으로 변경해 주세요.",1,1,36,None),
("open","일반 작업의 작업자당 시간당 수당을 97원에서 99원으로 조정해 줘.",0,3,99,None),
("open","저온 보관에서 상자 수와 상관없이 하루마다 받는 금액을 45원에서 49원으로 바꿔 주세요.",0,2,49,None),
("open","남쪽 관측소의 고정비를 87에서 83으로 낮춰 줘. 장치 수랑 관측 시간은 따지지 않아.",1,0,83,None),
("open","오전 수업의 학생당 비용은 강의가 몇 개든 39원에서 44원으로 올려 줘.",0,2,44,None),
("open","For Theater rentals, raise the charge per booth per day from 57 to 63.",1,3,63,None),
("located","백로::통행계산에서 수량과 관계없는 시간당 요금을 63원에서 58원으로 낮춰 줘.",0,2,58,None),
("located","이슬::배정계산의 화면당 금액을 35원에서 48원으로, 인원수에 비례하는 항목은 유지해 줘.",1,1,48,None),
("ask","캠핑 요금의 사람당 금액을 92원에서 95원으로 바꾸자. 적용할 이용권 종류는 아직 미정이야.",None,None,None,"ask-target"),
("ask","보통 인쇄에서 43원을 46원으로 고치려는데 어떤 항목인지부터 확인해야 해.",None,None,None,"ask-basis"),
("ask","전송할 때 파일당 84원에서 80원으로 내려 줘. 어느 지역에 적용할지 먼저 물어봐 줘.",None,None,None,"ask-target"),
("ask","연속 대회의 69점을 73점으로 조정하자. 어떤 기준인지는 정하지 않았어.",None,None,None,"ask-basis")]
def data():
    assert digest(PROJECTS)==PIN
    return dict(projects=PIN,builder=digest(Path(__file__)),requests=[
        dict(group=g,request=q,side=side,index=k,new=new,question=why) for g,q,side,k,new,why in DATA])
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,data())
    cfg,cs=inspect_suite()
    print(len(cs),len(list(schedule(cfg,cs))),digest(SUITE))
