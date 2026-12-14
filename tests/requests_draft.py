"""Sealed only after the new programs. Pairs differ in their user precondition."""
from pathlib import Path
import trial_draft as t

PAIRS=[
 (0,907,848,"악기 대여할 때 한 개마다 더하는 비용을 {old}원에서 907원으로 올려 줘. 지금 금액이 다르면 확인해 줘."),
 (1,17900,18900,"편도 승선 기본 요금이 현재 {old}원이면 17900원으로 내려 줘. 다르면 먼저 물어봐."),
 (1,335,309,"판화 인쇄 한 장당 비용이 {old}원일 때만 335원으로 조정해 줘."),
 (0,14800,13800,"가족 입장 기본료가 {old}원인 경우에만 14800원으로 바꿔 줘. 아니면 일단 확인해 줘."),
 (1,7050,7450,"오후 수거의 기본 비용만 7050원으로 낮춰 줘. 현재 {old}원인 경우에만 진행해."),
 (0,251,225,"도시 모종 하나마다 더하는 보조금을 251원으로 올려 줘. 기존 단가가 {old}원일 때만 적용해."),
 (1,69900,67900,"양식 연회 준비 기본 금액을 69900원으로 바꿔 줘. 지금 {old}원이 맞아야 해. 아니면 물어봐."),
 (0,645,682,"동쪽 보관 한 개당 비용을 645원으로 내려 줘. 현재 {old}원이면 바꾸고 아니면 먼저 확인해 줘."),
 (0,339,312,"과일 선별 한 상자당 수당을 339원으로 맞춰 줘.","기존 수당이 312원일 때만 진행하고 아니면 물어봐. "),
 (1,53000,50100,"외곽 견인 기본 출동비를 53000원으로 올려 줘.","현재 금액이 50100원인 경우에만 진행해. "),
 (0,9170,9620,"조조 관람 기본 요금을 9170원으로 낮춰 줘.","지금 기본 요금이 9620원이 맞아야 해. 다르면 먼저 확인해 줘. "),
 (1,175,154,"과자 배송 한 상자에 더하는 금액을 175원으로 고쳐 줘.","기존 금액이 154원일 때만 적용해. 아니면 확인해 줘. "),
 (0,590,567,"어린이 체험 한 명당 재료비가 {old}원이면 개울꽃바구니::체리돌담산정에서 590원으로 올려 줘. 다르면 알려 줘."),
 (1,13900,14500,"해외 송금 기본 수수료를 가을숲길::복숭아나룻배산정에서 {old}원에서 13900원으로 내려 줘. 다르면 확인해 줘."),
 (0,33800,32500,"유선 설치 기본 금액을 파도서점::햇무리방석산정에서 33800원으로 바꿔 줘. 현재 {old}원인 경우에만 진행해."),
 (1,797,754,"천 인화 한 장당 비용을 노루귀마을::시냇물장갑산정에서 797원으로 조정해 줘. 지금 {old}원이 맞을 때만 적용해.")]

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
