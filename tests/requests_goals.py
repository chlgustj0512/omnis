"""Human-style instructions, written after the projects were sealed."""
from trial_goals import *
PIN="f74ca0ae09d3b85ab568803cbfdee2afaa0c1e630cd52c5e6515183e56274329"
CASES=[
("open","화원에서 물을 줄 때 구역 수랑 상관없이 가동하는 매분마다 더하는 물의 양을 23에서 28로 늘려 줘.",1,2,28,None),
("open","일반 전투에서 적을 몇 번 처치했든 판당 딱 한 번 받는 기본 점수를 15점에서 20점으로 올려 줘.",0,0,20,None),
("open","영상실 대관에서 한 명이 한 시간 쓸 때마다 붙는 금액을 52원에서 49원으로 내려 줘.",1,3,49,None),
("open","북부로 보낼 때는 상자 수와 무관하게 한 구간 지날 때마다 더하는 요금을 64원에서 72원으로 변경해 주세요.",0,1,72,None),
("open","야간 연산에 쓰는 장치 한 대당 한 시간씩 부과되는 요율을 41원에서 35원으로 낮춰 줘.",1,3,35,None),
("open","산책길은 조명 하나를 추가할 때마다 딱 한 번 반영하는 값을 32에서 44로 변경해 줘. 점등 시간과는 관계없어.",0,1,44,None),
("open","장편 필름은 촬영일과 장면 수가 바뀌어도 항상 한 번만 들어가는 기본 분량을 19에서 24로 바꿔 줘.",1,0,24,None),
("open","열차는 승객 수랑 무관하게 정차할 때마다 드는 비용을 66원에서 61원으로 줄여 줘.",0,2,61,None),
("located","방울::진도합에서 정답 하나당 주는 점수를 37점에서 40점으로 올려 줘. 참가 수와 무관한 부분이야.",1,2,40,None),
("located","구름산::경험값에서 층마다 보석 한 개당 적용되는 경험치를 71에서 86으로 바꿔 줘.",0,3,86,None),
("ask","청소할 때 처음 한 번만 내는 요금을 54원에서 63원으로 인상해 줘. 어느 쪽에 적용할지는 아직 정하지 못했어.",None,None,None,"ask-target"),
("ask","내륙 쪽의 11원을 16원으로 바꿔 줘. 어느 비용 항목인지는 확인이 필요해.",None,None,None,"ask-basis")]
def data():
    assert digest(PROJECTS)==PIN
    return dict(projects=PIN,builder=digest(Path(__file__)),requests=[dict(group=g,request=q,side=s,index=k,new=v,question=t)for g,q,s,k,v,t in CASES])
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,data());print("PASS",len(inspect_suite()[1]),digest(SUITE))
