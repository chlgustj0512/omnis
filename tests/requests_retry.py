"""Clear and deferred versions with the same action and amount."""
from pathlib import Path
import trial_retry as t

PAIRS=[
 (0,201,"수동 포장에서 한 개마다 더하는 금액을 174원에서 201원으로 올려 줘.",
  "","아직 결정 전이야. 승인 나면 "),
 (1,4260,"비수기 체험 기본료를 지금 4580원에서 4260원으로 낮춰 줘.",
  "참여가 허가된 경우에 붙는 ","반영 여부는 내가 정할 거야. 결정하면 "),
 (1,76,"종이 재활용 한 건당 환급액을 63원에서 76원으로 조정해 줘.",
  "","아직 유리랑 종이 중에 못 정했어. 종이로 정하면 "),
 (0,7280,"동부 방문에 붙는 고정 비용을 7150원에서 7280원으로 바꿔 줘.",
  "방문 확정 시에만 붙는 조건은 그대로야. ","나중에 내가 확답하면 "),
 (1,2790,"택배 수선 기본료를 2790원으로 바꿔 줘. 지금은 2580원이야.",
  "","예산이 정해질 때까지 보류야. 확정되면 "),
 (0,304,"새벽 배송에 건마다 더하는 돈을 304원으로 내려 줘. 기존 단가는 319원이야.",
  "이번 변경은 확정이야. ","저녁 쪽을 바꾸라는 얘기도 있어. 어느 쪽인지 확인한 뒤에 "),
 (0,5530,"단체 투어 기본 접수비를 5530원으로 맞춰 줘. 현재 금액은 5310원이야.",
  "","담당자가 동의할 때까지 수정은 하지 마. 동의하면 "),
 (1,608,"상온 보관 단가를 608원으로 고쳐 줘. 지금 한 개당 581원 붙는 부분이야.",
  "입고 허가 조건은 유지해 줘. ","바로 적용할지는 미정이야. 적용하기로 하면 "),
 (1,115,"컬러 인쇄 한 장마다 더하는 금액만 115원으로 바꿔 줘.",
  "","지금 단가가 81원인 경우에만 진행하고 다르면 먼저 물어봐. "),
 (0,9490,"소형 가구에 붙는 기본 운송비만 9490원으로 내려 줘.",
  "","현재 기본 운송비가 9850원이어야 해. 다르면 일단 멈추고 확인해 줘. "),
 (1,35100,"현장 통역 기본 지급액을 35100원으로 올려 줘.",
  "통역을 완료해야 받는 조건은 유지해. ","기존 지급액이 32000원일 때만 진행해. 아니면 나한테 물어봐. "),
 (0,368,"일반 현상에서 한 장마다 더하는 금액을 368원으로 조정해 줘.",
  "","현재 324원인지 먼저 확인해 줘. 아니면 바꾸지 말고 물어봐. 맞으면 "),
 (1,970,"장기 대여 건당 추가액을 루비나팔::감귤초원산정에서 963원에서 970원으로 조정해 줘.",
  "","한 번 더 검토할게. 내가 승인하면 "),
 (0,6520,"실습 강의 준비금을 귤빛등불::꿀벌오솔길산정에서 6520원으로 내려 줘.",
  "","지금 6900원이 맞을 때만 진행해. 아니면 먼저 확인을 요청해 줘. "),
 (0,1980,"유료 관람 지원금을 파란등불::느릅나무길산정에서 1980원으로 올려 줘. 기존 지원금은 1830원이야.",
  "","지금은 수정하지 마. 승인되면 "),
 (1,562,"남쪽 수거 건당 추가 금액을 민들레성곽::산딸기산책길산정에서 529원에서 562원으로 올려 줘.",
  "수거가 인정됐을 때만 적용하는 건 그대로 두고 ","북쪽과 남쪽 중 어디를 바꿀지 아직 미정이야. 남쪽으로 결정되면 ")]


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
