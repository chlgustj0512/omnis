"""Requests written after the multilingual projects and local scopes were sealed."""
from trial_equivalence import *
PIN="bbb6fcdd0a6bbcff80ffaf8c6e520ee3371d24a43e9a9a566c9f54c9e460d756"
TASKS=[
("open","강당 대관에서 의자당 붙는 금액을 33원에서 36원으로 변경해 주세요. 시간과는 관계없어요.",1,1,36,None),
("open","일반 수선은 접수할 때 딱 한 번 받는 기본료를 71원에서 65원으로 내려 줘.",0,0,65,None),
("open","휴일에는 객실당 하루마다 82원에서 90원으로 올리자.",1,3,90,None),
("open","심야 탑승에 시간당 따로 더하는 요금을 25원에서 30원으로 변경해 주세요.",1,2,30,None),
("open","서부 발전량에 패널 한 대를 추가할 때마다 반영하는 값을 52에서 56으로 바꾸자.",0,1,56,None),
("open","무료 퀴즈에서 정답을 맞힐 때마다 주는 점수를 43점에서 49점으로 올려 주세요.",1,1,49,None),
("open","북항의 선원이 한 명 늘어날 때마다 지급하는 수당을 75원에서 80원으로 조정해 줘.",0,1,80,None),
("open","봄철 체험에서 나무 한 그루를 심을 때마다 받는 금액을 42원에서 39원으로 낮춰 줘.",0,1,39,None),
("open","For Cloud, change the hourly charge per hour from 29 to 26.",0,2,26,None),
("open","긴급 배송에서 한 번만 받는 접수료를 37원에서 40원으로 변경해 줘.",0,0,40,None),
("open","정규 경기의 관문을 하나 통과할 때마다 받는 점수를 16점에서 21점으로 올려 줘.",0,1,21,None),
("open","야간 점검 때 카메라 한 대당 지급하는 금액을 36원에서 45원으로 올려 줘.",1,2,45,None),
("open","사업 고객에게 청구하는 회선당 비용을 62원에서 59원으로 인하해 줘. 가입 기간은 상관없어.",1,1,59,None),
("open","Bulk 판매에서 ticket 한 장을 추가할 때마다 붙는 비용을 84원에서 81원으로 내려 줘.",1,1,81,None),
("open","도심 쪽은 방문 횟수에 곱하는 단가를 54원에서 57원으로 조정해 줘.",0,2,57,None),
("open","보관 쪽은 박스 하나를 한 주 맡길 때마다 받는 금액을 63원에서 66원으로 바꿔 줘.",0,3,66,None),
("located","모래알::예산계수에서 건물이나 면적에 관계없이 한 번만 잡는 값을 67에서 74로 변경해 줘.",1,0,74,None),
("located","천리향::기간제에서 사물함당 요금을 89원에서 94원으로 올려 줘.",0,1,94,None),
("located","구리::제작경비에서 장면을 한 개 추가할 때마다 붙이는 74원을 79원으로 인상해 주세요.",1,1,79,None),
("ask","교재당 44원에서 47원으로 변경하려고 해. 어느 과정에 적용할지 먼저 물어봐 줘.",None,None,None,"ask-target"),
("ask","토요일에 32원 받던 항목을 35원으로 올려 줘. 무슨 기준이었는지 잘 모르겠어.",None,None,None,"ask-basis"),
("ask","대량 저장의 18원에서 21원으로 바꾸려는데 기준을 먼저 확인해 줘.",None,None,None,"ask-basis"),
("ask","Change the price per visit from 58 to 62. Ask me which area first.",None,None,None,"ask-target")]
def data():
    assert digest(PROJECTS)==PIN
    return dict(projects=PIN,builder=digest(Path(__file__)),requests=[
        dict(group=g,request=q,side=j,index=k,new=v,question=why)for g,q,j,k,v,why in TASKS])
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,data())
    cfg,cs=inspect_suite();seq=list(schedule(cfg,cs))
    assert len(seq)==len(set((m if a=="model"else a,i)for m,i,a in seq))==len(cs)*5
    print("PASS",len(seq),digest(SUITE))
