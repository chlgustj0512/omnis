"""Clear and deferred versions with the same action and amount."""
from pathlib import Path
import trial_approval as t

PAIRS=[
 (1,1560,"특급 세탁할 때 옷 한 벌마다 붙는 요금 하나를 1420원에서 1560원으로 올려 줘.",
  "","요금 조정이 확정되면 그때 "),
 (0,2080,"시내 배송 한 번에 받는 기본료 하나를 2080원으로 낮춰 줘.",
  "주문을 받으면 ","요금 인하를 할지 아직 몰라. 승인 나면 "),
 (1,5520,"야간 간병을 신청할 때 시간당 추가 비용을 5520원으로 바꿔 줘.",
  "","아직 검토 중인데, 통과되면 "),
 (0,386,"동쪽에서 채집한 물건 한 개당 보너스를 347점에서 386점으로 올려 줘.",
  "정산할 때 ","지금 말고 새 기준에 합의한 뒤에만 "),
 (0,305,"가족 체험의 인당 추가 요금을 305원으로 조정해 줘.",
  "변경안은 이미 정해졌으니 지금 ","변경안은 아직 정해지지 않았어. 확정 후에만 "),
 (1,890,"캔 분리수거 보상을 한 개당 826점에서 890점으로 올려 줘.",
  "이미 결정됐어. 오늘부터 ","의결 결과를 기다리고 있어. 가결되면 "),
 (0,3950,"주말에 빌릴 때 내는 기본료를 3950원으로 내려 줘.",
  "결재가 끝났으니까 바로 ","결재가 끝나고 나서만 "),
 (1,7150,"야외 촬영에 한 번 붙는 비용을 7150원으로 바꿔 줘.",
  "담당자가 승인했어. 지금 ","담당자의 허락을 받기 전이야. 허락이 떨어지면 "),
 (1,335,"자동 번역은 유지하고 수동 번역의 장당 비용 한 항목만 335원으로 올려 줘.",
  "","아직 심사 전이야. 승인되면 "),
 (0,133,"서양 그림에 주는 기본 점수만 133점으로 바꿔 줘. 동양 그림은 건드리지 마.",
  "오늘부터 ","심사위원들이 동의하는 경우에만 "),
 (1,407,"평면 인쇄는 그대로 두고 입체 인쇄의 개당 추가 금액만 372원에서 407원으로 올려 줘.",
  "","변경 여부는 미정이야. 결정된 다음에 "),
 (0,9010,"온라인 강연의 기본 참가비만 9010원으로 내려 줘. 현장 강연은 그대로야.",
  "접수할 때 ","승인을 받을 때까지 보류하고, 승인되면 "),
 (1,565,"냉장 보관의 하루치 요금을 복숭아꽃::나팔장미산정에서 565원으로 조정해 줘.",
  "","검토를 마친 다음에만 "),
 (0,3610,"남부 출동 보상을 코스모스밭::오솔길끝산정에서 3450점에서 3610점으로 올려 줘.",
  "이미 확정했어. ","합의가 되면 그때 "),
 (1,4510,"무선 점검에서 한 번 받는 비용을 들판우체국::잠든고래산정에서 4510원으로 낮춰 줘.",
  "바로 ","지금은 논의 중이야. 결정이 나면 "),
 (0,956,"기초 실습 인당 비용을 온누리뜰::줄무늬별산정에서 956원으로 바꿔 줘.",
  "진행하기로 했어. ","아직 결론이 안 났어. 진행하기로 하면 ")]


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
