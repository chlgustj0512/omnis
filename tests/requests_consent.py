"""Clear and deferred versions with the same action and amount."""
from pathlib import Path
import trial_consent as t

PAIRS=[
 (1,163,"봄 전시의 관람객 한 명당 추가 금액 하나를 136원에서 163원으로 올려 줘.",
  "지금 관람객이 동의하면 붙는 ","운영진이 동의하면 그때 "),
 (0,2860,"산지 하역 기본료를 2860원으로 바꿔 줘.",
  "화주가 승인한 경우에만 청구되는 항목이야. 지금 ","사장이 변경안을 승인한 경우에만 "),
 (0,66,"문자 알림의 건당 비용 한 항목만 66원으로 조정해 줘.",
  "지금 수신에 동의할 때만 적용되는 ","요금 변경에 전원이 동의할 때만 "),
 (1,3790,"법인 구독 월 기본료를 3790원으로 낮춰 줘.",
  "결제를 허용하면 나가는 요금 중 지금 ","이사회가 허용하면 그 뒤에 "),
 (0,2670,"밤 순찰 때 한 번 받는 기본 수당을 2670원으로 올려 줘.",
  "금액은 어제 정해졌어. 바로 ","금액을 아직 못 정했어. 확정되는 대로 "),
 (1,126,"주말 등산 보상 중 한 명마다 더하는 점수 하나를 126점으로 바꿔 줘.",
  "승인 났으니까 오늘부터 ","승인 신청만 해 놨어. 답이 오고 나서 "),
 (1,4880,"우등 승차 기본요금 한 항목을 5120원에서 4880원으로 내려 줘.",
  "운임 인하를 최종 결재했어. ","결재를 받을 때까지는 기다렸다가, 결재가 나면 "),
 (0,908,"실내 공연에 인당 붙는 요금을 908원으로 조정해 줘.",
  "담당자와 이미 합의했으니 ","담당자와 합의가 이뤄지고 나서 "),
 (1,470,"서쪽 양식 출하 보상 중 한 마리당 붙는 금액 하나만 470원으로 바꿔 줘.",
  "","아래 내용은 예시야. 어느 쪽을 바꿀지 의논 중이야. "),
 (0,3290,"국산 조립 기본 수당을 3290원으로 올려 줘. 수입 조립은 건드리지 마.",
  "","작업반장이 오케이 하면 그때 "),
 (1,6940,"종일 견습의 기본 일당을 6940원으로 바꿔 줘.",
  "반일 견습은 그대로 두고 ","인사팀에서 이번 안을 통과시키면 "),
 (0,181,"일반 배식 한 끼에 추가되는 비용 한 가지를 181원으로 올려 줘.",
  "식사 인원 계산할 때 ","지금 적용하지 말고 개정안 검토가 끝난 후에 "),
 (0,809,"내륙 회수에서 상자마다 붙는 요금을 초롱꽃밭::대숲바람산정에서 809원으로 올려 줘.",
  "지금 회수에 동의하면 부과되는 ","배송 업체가 인상에 동의한 다음에 "),
 (1,2390,"긴 녹음 기본료를 강아지풀::가을바다산정에서 2390원으로 조정해 줘.",
  "녹음에 동의하는 경우에만 나가는 비용을 바로 바꾸자. ","사전 동의를 받으면 그때 "),
 (1,1370,"오후 발권 기본 수수료를 종이학길::언덕별장산정에서 1370원으로 내려 줘.",
  "변경은 승인됐어. ","승인 대기 중이야. 허가가 떨어지면 "),
 (0,502,"어린이 도시락 한 개당 더하는 값을 하얀물결::바람개비길산정에서 502원으로 바꿔 줘.",
  "","다음 요청은 실행하지 말고 비용만 따져 줘. ")]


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
