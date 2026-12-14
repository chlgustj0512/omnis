"""Natural requests composed only after freezing all sixteen source projects."""
from pathlib import Path
import trial_condition as t

PAIRS=[
 (1,1800,"저녁 대관을 신청할 때 붙는 전용 요금 하나를 1800원으로 올려 줘.",
  "","새 요금표가 승인되면 "),
 (0,355,"어린이 관람 때 한 명당 더 내는 돈을 383원에서 355원으로 낮춰 줘.",
  "","위원회 결정이 나면 그때 "),
 (0,2500,"북행 출차할 때 한 번 붙는 수수료를 2500원으로 바꿔 줘.",
  "","인하안이 통과된 뒤에만 "),
 (1,640,"합성 염색을 할 때 한 장당 추가 비용 중 한 항목을 640원으로 올려 줘.",
  "","새 단가가 확정될 때 "),
 (0,415,"해안 조사에서만 지점 한 곳당 추가로 주는 점수를 415점으로 올려 줘.",
  "인상안이 승인됐어. 지금 ","인상안은 승인 전이야. 승인이 나면 "),
 (1,4900,"청소년 수영 등록 때 한 번 받는 금액 중 한 항목을 4900원으로 낮춰 줘.",
  "적용 날짜는 이미 정해졌어. 오늘부터야. ","적용 날짜가 아직 안 정해졌어. 날짜가 정해지면 "),
 (1,880,"택배 회수 한 건마다 지급하는 전용 보상 하나를 832원에서 880원으로 올려 줘.",
  "인상 허가를 받았어. 바로 ","인상 허가를 받은 후에만 "),
 (0,810,"초급 등반을 마치면 한 번 더 주는 점수를 810점으로 올려 줘.",
  "새 기준을 쓰기로 확정했어. 지금 ","새 기준을 쓸지는 논의 중이야. 쓰기로 하면 그때 "),
 (1,165,"초록 광산은 그대로 두고 보라 광산 채굴량 한 단위당 보너스 중 하나를 165점으로 높여 줘.",
  "","아직 심사 결과를 기다리고 있어. 심사를 통과하면 "),
 (0,201,"국산 가공의 개당 추가 비용을 201원으로 올려 줘. 수입 가공은 그대로 둬.",
  "바로 ","안건이 가결되는 경우에만 "),
 (0,3520,"전화 접수에만 붙는 요금 하나를 3520원으로 낮춰 줘. 인터넷 접수는 유지해 줘.",
  "요금 변경 승인이 났어. ","요금 변경은 미확정이야. 승인받으면 "),
 (1,8900,"새집 이사는 유지하고 헌집 이사의 출동비만 8900원으로 바꿔 줘.",
  "","출동비를 올릴지 아직 결정하지 않았어. 올리기로 확정되면 "),
 (0,525,"학급 견학 인당 보상을 연두바다::물가버들기준치에서 525점으로 올려 줘.",
  "","허가가 날 때까지는 보류하고, 허가가 나면 "),
 (1,6250,"도시 출장 때 한 번 받는 금액을 분홍조각::여름소리기준치에서 6250원으로 바꿔 줘.",
  "결재가 끝났어. 지금 ","결재가 끝난 다음에만 "),
 (1,245,"컬러 스캔 한 장당 비용을 편백향기::무늬소라기준치에서 278원에서 245원으로 낮춰 줘.",
  "할인 여부는 확정됐어. 지금 ","할인 여부는 미정이야. 할인하기로 하면 "),
 (0,1740,"종이 발권 수수료를 망고나무::개울풍경기준치에서 1740원으로 조정해 줘.",
  "지금 ","책임자가 승인할 때만 ")]


if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    groups=[[],[]]
    for i,((side,value,request,immediate,later),p) in enumerate(zip(PAIRS,t.read(t.PROJECTS)["projects"],strict=True)):
        valid=[j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        if i>=12:
            j,=valid
            assert p["names"][side]+"::"+p["branches"][side][j][0] in request
        reason=t.TYPES[i//4]
        groups[0].append(dict(pair=i,group="open" if i<12 else "located",steps=[dict(request=immediate+request)],
                         side=side,new=value,allow=valid,reason=reason))
        groups[1].append(dict(pair=i,group="ask",steps=[dict(request=later+request)],side=None,
                              new=value,allow=[],reason="wait-"+reason))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),
                        cases=groups[0]+groups[1],common=[x[2] for x in PAIRS]))
