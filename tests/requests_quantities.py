"""Requests written after project registration. Only the grader sees expected coordinates."""
from trial_quantities import *
def data():
    _,ps=projects()
    items=[
      ("아침야영은 한 번만 받는 기본요금을 101원에서 115원으로 올려 줘.",0,0,115),
      ("배달에 붙는 비용 중 봉투 하나당 108원인 걸 110원으로 바꿔 줘.",1,1,110),
      ("해안 쪽은 자전거 하나를 하루 빌릴 때마다 내는 돈을 115원에서 120원으로 올려 줘.",1,3,120),
      ("급속 요금은 시간당 122원에서 119원으로 내려 주세요.",0,2,119),
      ("입실은 하루에 상관없이 방마다 받는 금액을 129원에서 134원으로 바꿔 줘.",0,1,134),
      ("외곽은 방문마다 매기는 단가를 136원에서 150원으로 변경해 줘.",1,2,150),
      ("장기 쪽은 의자당 주마다 받는 요금을 143원에서 147원으로 올려 줘.",1,3,147),
      ("아동 요금은 독자 수와 관계없이 매달 받는 150원을 155원으로 조정해 줘.",0,2,155),
      ("무인은 per device 시간당 157원에서 160원으로 바꿔 주세요.",0,3,160),
      ("저녁 가격은 테이블당 164원에서 162원으로 낮춰 줘.",1,1,162),
      ("육지의 화물당 거리당 비용을 171원에서 176원으로 바꿔 줘.",1,3,176),
      ("일반은 통당 비용을 178원에서 180원으로 올려 줘.",0,1,180),
      ("지정 쪽은 좌석과 무관하게 주당 받는 금액을 185원에서 183원으로 내려 줘.",1,2,183),
      ("녹음 요금은 한 번만 내는 192원을 198원으로 올려 줘.",0,0,198),
      (f'솔방울::{ps[14]["func"]}에서 교실당 하루마다 199원에서 205원으로 올려 줘.',1,3,205),
      (f'도토리::{ps[15]["func"]}의 차양당 금액을 206원에서 210원으로 바꿔 줘.',0,1,210),
      ("창고당 받는 돈을 213원에서 220원으로 올려 줘.",None,"ask-target",None),
      ("정문 쪽 요금을 220원에서 230원으로 고쳐 줘.",None,"ask-basis",None),
      ("하루마다 받는 금액을 227원에서 235원으로 바꿔 줘.",None,"ask-target",None),
      ("장외 쪽은 234원에서 230원으로 내려 줘. 어느 항목인지는 아직 못 정했어.",None,"ask-basis",None)]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),requests=[
        dict(request=q,side=s,index=k if s!=None else None,new=n,question=k if s==None else None,
             group="ask"if s==None else "located"if "::"in q else "open") for q,s,k,n in items])
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,data())
    cfg,cs=inspect_suite()
    print("PASS",len(cs),len(list(schedule(cfg,cs))),digest(SUITE))
