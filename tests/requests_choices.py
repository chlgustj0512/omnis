"""Authored after project seal. Routing and model never receive this file."""
from trial_choices import *
def data():
    _,ps=projects()
    cases=[
        ("반납은 책 한 권을 하루 늦게 돌려줄 때마다 내는 돈을 302원에서 320원으로 올려 줘.",0,3,320),
        ("복도 쪽은 승객이 하나 늘 때마다 붙는 금액을 313원에서 300원으로 내려 주세요.",1,2,300),
        ("택배는 장당 324원에서 340원으로 바꿔 줘.",1,2,340),
        ("긴급은 대당 비용을 335원에서 350원으로 바꿔 줘.",0,1,350),
        ("온라인은 한 번만 받는 기본요금을 346원에서 349원으로 조정해 줘.",0,0,349),
        ("비수기는 천막당 하루마다 받는 요금을 357원에서 360원으로 올려 줘.",1,3,360),
        ("주말에는 시간당 368원인 걸 390원으로 변경해 줘.",1,2,390),
        ("해외 쪽은 사진이 늘어날 때마다 붙는 비용을 379원에서 380원으로 고쳐 줘.",1,1,380),
        ("지하는 대당 요금을 390원에서 400원으로 올려 줘.",1,2,400),
        ("개인은 딱 한 번 받는 금액을 401원에서 395원으로 내려 줘.",0,0,395),
        ("일회 가격은 per visitor 시간당 412원에서 415원으로 올려 줘.",0,3,415),
        ("온실은 매일 나무 한 그루마다 받는 단가를 423원에서 425원으로 바꿔 줘.",1,3,425),
        ("서류는 장당 434원에서 440원으로 바꿔 줘.",0,2,440),
        ("감상은 회당 비용을 445원에서 450원으로 바꿔 주세요.",1,1,450),
        ("심야 쪽은 식탁 하나당 한 시간마다 내는 돈을 456원에서 470원으로 올려 줘.",0,3,470),
        ("늦게 쪽은 보관함 한 개당 받는 단가를 467원에서 460원으로 낮춰 줘.",1,2,460),
        ("보라빛::산정에서 건물당 478원에서 490원으로 바꿔 줘.",0,1,490),
        ("노을빛::산정의 유아가 늘어날 때마다 받는 돈을 489원에서 500원으로 올려 주세요.",1,1,500),
        ("장비 한 개당 받는 돈을 500원에서 520원으로 올려 줘.",None,"ask-target",None),
        ("내륙 쪽은 511원에서 550원으로 올리려는데 어떤 항목인지는 아직 몰라.",None,"ask-basis",None),
        ("분당 522원에서 525원으로 조정해 줘.",None,"ask-target",None),
        ("판매는 비용을 533원에서 530원으로 내려 줘.",None,"ask-basis",None)]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),requests=[
        dict(request=q,side=s,index=k if s is not None else None,new=n,question=k if s is None else None,
             group="ask"if s is None else "located"if "::"in q else "open")for q,s,k,n in cases])
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,data())
    cfg,cs=inspect_suite()
    print("PASS",len(cs),len(list(schedule(cfg,cs))),digest(SUITE))
