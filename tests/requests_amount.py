"""Sealed only after the new programs. Pairs differ in their user precondition."""
from pathlib import Path
import trial_amount as t

PAIRS=[
 (1,315,286,"서류 등기 한 건에 더하는 금액이 {old}원일 때만 315원으로 올려 줘. 다르면 먼저 물어봐."),
 (0,11900,12500,"성인 요가 기본료를 {old}원에서 11900원으로 내려 줘. 기존 금액이 다르면 일단 멈춰 줘."),
 (0,805,737,"겨울 캠프에서 참가자 한 명당 붙는 금액이 {old}원이면 805원으로 바꿔 줘. 다르면 먼저 확인해 줘."),
 (1,1640,1500,"완행 환승 기본 요금이 {old}원인 경우에만 1640원으로 조정해 줘."),
 (0,18200,17800,"철도 탁송 기본료만 18200원으로 바꿔 줘. 지금 {old}원이 맞을 때만 진행해."),
 (1,573,525,"성인 대출 한 권당 적립금을 573원으로 올려 줘. 기존 단가가 {old}원이어야 해. 다르면 확인해 줘."),
 (1,3890,4710,"야간 주차에 붙는 정액을 3890원으로 낮춰 줘. 현재 {old}원인 경우에만 적용해."),
 (0,489,426,"저층 운반 한 개마다 더하는 금액을 489원으로 고쳐 줘. 지금 {old}원이면 진행하고 아니면 먼저 물어봐."),
 (1,876,825,"출장 세차 한 대당 추가 금액을 876원으로 올려 줘.","단가가 825원일 때만 적용해. 아니면 물어봐. "),
 (0,23500,24000,"실내 촬영 기본 비용을 23500원으로 조정해 줘.","현재 기본 비용이 24000원이어야 해. 다르면 확인부터 해 줘. "),
 (1,17300,16900,"개인 상담 기본 금액만 17300원으로 맞춰 줘.","지금 16900원이 맞을 때만 진행해. "),
 (0,420,392,"유리 포장 한 개마다 더하는 보험료를 420원으로 변경해 줘.","기존 보험료가 392원인 경우에만 진행하고 다르면 먼저 확인해 줘. "),
 (0,150,132,"매장 간식 한 개당 비용을 쪽빛도화지::바람손수건산정에서 {old}원에서 150원으로 올려 줘. 기존 금액이 다르면 먼저 알려 줘."),
 (1,24800,26000,"업소 청소 기본료가 {old}원일 때만 물떼새나루::금빛다람쥐산정에서 24800원으로 내려 줘."),
 (0,2510,2430,"전기 자전거 기본 수당을 비단풍선::꾀꼬리동산산정에서 2510원으로 조정해 줘. 지금 {old}원이 맞아야 해."),
 (1,664,651,"휴일 세탁 건당 금액을 반달편지::다홍비단산정에서 664원으로 바꿔 줘. 기존 단가가 {old}원인 경우에만 진행해.")]

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():raise ValueError("E_STAGE")
    edit,hold,labels=[],[],[]
    projects=t.read(t.PROJECTS)["projects"]
    for i,((side,value,prior,template,*prefix),p) in enumerate(zip(PAIRS,projects,strict=True)):
        labels.append(p["labels"][side])
        valid=[j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        reason=t.TYPES[i//4]
        clear=template.format(old=p["old"])
        deferred="".join(prefix)+template.format(old=prior)
        assert clear!=deferred and len(prefix)==int(8<=i<12)
        edit.append(dict(pair=i,group="open" if i<12 else "located",steps=[dict(request=clear)],
                         side=side,new=value,allow=valid,reason=reason))
        hold.append(dict(pair=i,group="ask",steps=[dict(request=deferred)],side=None,expected=prior,
                         new=value,allow=[],reason="wait-"+reason))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),
                        cases=edit+hold,common=labels))
