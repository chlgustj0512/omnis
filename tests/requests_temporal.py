"""Evaluation requests after the sources and protocol were sealed."""
from pathlib import Path
import trial_temporal as t

REQUESTS=[
 (0,500,"해변 순찰을 시작할 때 한 번 받는 462점을 500점으로 올려 줘. 전용 항목이야."),
 (1,210,"유인 반납할 때 물건마다 내는 돈 중 전용 항목 하나를 210원으로 낮춰 줘."),
 (0,3200,"야외 관람을 신청할 때 한 번만 더하는 비용 중 2750원인 것 하나를 3200원으로 올려 줘."),
 (1,155,"일반 대여로 신청할 때 한 권당 추가로 주는 점수를 155점으로 줄여 줘."),
 (1,4600,"개통할 때 한 번 더 내는 4260원짜리 전용 항목 하나를 4600원으로 올려 줘. 무선 쪽이야."),
 (0,310,"발송할 때 상자마다 더 받는 금액을 310원으로 낮춰 줘. 도서 발송 전용이야."),
 (1,680,"착륙할 때 한 번 더해지는 615점을 680점으로 바꿔 줘. 오른쪽 전용 점수야."),
 (0,790,"예약할 때 한 명당 추가로 할인되는 금액 하나를 790원으로 줄여 줘. 새벽 예약에서만 쓰는 항목이야."),
 (1,1500,"우편 발급은 그대로 두고 전자 발급에 한 번만 붙는 1780원 항목 하나를 1500원으로 바꿔 줘."),
 (0,300,"본선 완주 한 건마다 추가하는 포인트를 300점으로 올려 줘. 예선 완주는 유지해 줘."),
 (1,5700,"시내 반출은 유지하고 교외 반출 한 건에서 한 번만 더하는 5960원을 5700원으로 내려 줘."),
 (0,580,"북문 퇴장 한 명당 더하는 전용 항목 하나를 580점으로 늘려 줘. 남문 쪽은 그대로 둬."),
 (0,3990,"천장 도장할 때 한 번 더하는 요금을 은행잎::바위솔수치에서 3640원에서 3990원으로 올려 줘."),
 (1,490,"감나무잎::새소리수치에서 강변 청소에 참가할 때 한 명당 쌓이는 461점을 490점으로 올려 줘."),
 (1,7200,"노랑나비::별빛밤수치에서 수거할 때 한 번 더 내는 비용을 7420원에서 7200원으로 낮춰 줘."),
 (0,900,"청개구리::달팽이자리수치에서 왕복 항해 1인당 더 내는 935원을 900원으로 바꿔 줘."),
 (None,2800,"검수할 때 한 번 내는 2660원 항목 하나를 2800원으로 올려 줘. 한 방식만 바꿔야 돼."),
 (None,450,"여름 강습에만 붙는 금액을 눈사슴::선인장수치에서 인당 418원에서 450원으로 올려 줘."),
 (None,7100,"수수료를 일괄 조정할 때 인쇄 접수 한 번에 더하는 7480원을 7100원으로 줄여 줘. 일괄 조정 일정은 미정이야."),
 (None,700,"다른 지원금을 올리면 농촌 체험에만 주는 인당 675원 항목 하나를 700원으로 늘려 줘. 지원금 결정은 아직 안 났어.")]

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    cases=[]
    for i,((side,new,q),p) in enumerate(zip(REQUESTS,t.read(t.PROJECTS)["projects"],strict=True)):
        valid=[] if side is None else [j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        reason=["early","late","both","named","missing"][i//4]
        if reason=="named":
            j,=valid
            assert p["names"][side]+"::"+p["branches"][side][j][0] in q
        cases.append(dict(group="open" if i<12 else "located" if i<16 else "ask",steps=[dict(request=q)],
                          side=side,new=new,allow=valid,reason=reason))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),cases=cases))
