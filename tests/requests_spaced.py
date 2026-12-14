"""Clear and deferred versions with the same action and amount."""
from pathlib import Path
import trial_spaced as t

PAIRS=[
 (0,672,"봄 묘목 한 그루마다 붙는 추가 비용 한 항목을 624원에서 672원으로 올려 줘.",
  "","시범안이 승인되면 그때 "),
 (1,3630,"밀 제분의 기본요금 하나만 3630원으로 내려 줘.",
  "지금부터 ","검토 중인 요청을 전해 줄게. 지금은 실행하지 마. "),
 (1,7350,"은 세공을 맡기면 한 번 받는 기본 공임을 7350원으로 바꿔 줘.",
  "","동의가 필요해. 동의서를 받은 다음에만 "),
 (0,572,"동 관람석에 한 명당 붙는 추가 요금 하나를 572원으로 조정해 줘.",
  "","아직 어느 쪽을 바꿀지 정하지 않았어. 한쪽을 예로 들자면 이래. "),
 (1,1580,"원격 상담의 기본료 한 항목을 1580원으로 내려 줘. 대면 상담은 건드리지 마.",
  "","승인 전엔 적용하지 말고, 승인이 나면 "),
 (0,989,"공용 사물함의 하루치 비용을 955원에서 989원으로 올려 줘. 개인 사물함은 건드리지 마.",
  "","변경할지 검토만 해 줘. 다음 제안은 아직 확정 전이야. "),
 (0,7660,"새벽 수영에 붙는 기본료를 7660원으로 바꿔 줘. 저녁 수영은 건드리지 마세요.",
  "오늘부터 ","아직은 양쪽 다 그대로 둬. 허가가 떨어지면 "),
 (1,265,"고급 포장의 개당 추가 금액 한 항목만 265원으로 올려 줘. 기본 포장은 건드리지 말아 줘.",
  "","이 요청은 취소됐어. 원래 문구는 이거야. "),
 (1,243,"청소년독서 보상 중 책 한 권마다 붙는 점수 하나를 243점으로 바꿔 줘.",
  "","심사 결과가 아직 안 나왔어. 통과되면 "),
 (0,2480,"일반주차 기본료를 2620원에서 2480원으로 내려 줘.",
  "","바로 적용하지 말고 결정된 다음에 "),
 (0,1245,"개별 견학의 인당 추가 비용 한 항목을 1245원으로 올려 줘.",
  "단체 견학은 유지하고 ","어느 쪽에 적용할지는 미정이야. 예시로 적어 볼게. "),
 (1,4420,"복도 좌석에 한 번 붙는 요금을 4420원으로 낮춰 줘.",
  "예약할 때 ","위원회에서 동의할 때에만 "),
 (0,392,"도심 운반의 상자당 추가 요금을 꽃무늬섬::도토리길산정에서 392원으로 바꿔 줘.",
  "","고객이 동의하면 그 뒤에 "),
 (1,8310,"실내 대관 기본료를 종이호수::늘푸른집산정에서 8310원으로 내려 줘.",
  "오늘부터 ","아직 확정이 안 됐어. 확정되면 "),
 (1,3530,"특별 검진의 기본 비용을 호수솜털::청포도밭산정에서 3530원으로 올려 줘.",
  "","이번엔 적용하지 말고 가능한지만 봐 줘. 변경 문구는 이거야. "),
 (0,278,"개인 식권 한 장에 더하는 금액을 계란꽃길::누런들판산정에서 278원으로 조정해 줘.",
  "","추가 결재를 받고 나서만 ")]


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
