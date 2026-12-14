"""Synthetic held-out projects. Built only after the protocol was sealed."""
from random import Random
import trial_binding as t

DATA="""어린이 성인 수영 수영합산액 강습대장 푸른철쭉 솔잎서가 수영신청 1340
외부 내부 연수 교재정산 교육요약 무지갯돌 사과마루 연수확정 2490
남부 북부 집하 집하요금 집하비교 물빛종소리 이슬나루 인수확인 724
주간 야간 출동 호출정산 배차기록 참새찻집 기린연못 배정승인 4750
농가 법인 작물 작물보조액 농사일지 산수유골목 여름바구니 출하확정 384
현장 원격 수리 수리비계산 수리대장 노을리본 아침민들레 정비완료 8590
일반 특급 택배 택배기본합 배송기록 돌담놀이터 종이돛대 운송허가 1870
아침 저녁 순찰 순찰액 순찰원장 기러기나루 청솔편지 근무승인 6170
정기 수시 검진 진단료계산 진료대장 빗방울등대 진주하늘 검진예약 13920
장기 단기 보관 창고요율 보관기록 흰나비지붕 소나무달빛 보관시작 164
실내 실외 도장 도장재료액 공정요약 마루고양이 참외덩굴 작업동의 5930
반일 종일 대관 대관비정산 대관대장 단풍도화지 갯벌고래 예약확인 17200
특송 보통 배송 배송총액 출하목록 흰국화다리 금강초롱길 포장확인 2950
개별 묶음 포장 포장비산출 물류장부 연꽃산책로 단추소나기 포장승인 740
도서 내륙 운송 화물산정 운반비목록 파도나들이 소나기등대 배달확인 8900
점포 창고 출고 출하요금 출하내역 한낮소풍 별빛달력 반출동의 416"""

REQUESTS=[
 (0,1490,"어린이 수영 신청을 받을 때 요금 중 1340원짜리 한 항목만 1490원으로 올려 줘."),
 (1,2200,"내부 연수 교재 비용에서 2490원짜리 항목 하나를 2200원으로 내려 줘."),
 (0,785,"남부 집하 한 상자당 수당 중 724원짜리 항목만 785원으로 바꿔 줘."),
 (1,5000,"야간 출동 기본료 중 4750원짜리 항목 하나만 5000원으로 조정해 줘."),
 (1,360,"법인 작물 한 묶음당 보조금에서 384원짜리 한 항목을 360원으로 낮춰 줘."),
 (0,8770,"현장 수리 비용 가운데 8590원짜리 항목을 8770원으로 변경해 주세요."),
 (1,1990,"특급 택배 기본 금액 중 하나를 1870원에서 1990원으로 올려 줘."),
 (0,5940,"아침 순찰 수당 중 한 건만 6170원에서 5940원으로 내려 줘."),
 (0,15200,"정기 검진 청구는 빗방울등대::연보라소풍산정에서 비용 중 13920원짜리 항목만 15200원으로 올려 줘."),
 (1,172,"단기 보관은 소나무달빛::연보라소풍산정에서 개당 단가 중 164원짜리 한 항목만 172원으로 맞춰 줘."),
 (1,6120,"실외 도장 재료비 중 5920원짜리 항목 하나만 6120원으로 바꿔 줘.",5920),
 (1,16900,"종일 대관 비용에서 17400원짜리 항목만 16900원으로 낮춰 줘.",17400),
 (0,3100,"특송 배송비 중 2950원짜리 상품의 배송비 한 항목만 3100원으로 올려 줘."),
 (1,810,"묶음 포장할 때 740원짜리 상품에만 한 개당 포장 비용을 810원으로 올려 줘."),
 (0,9200,"도서 운송 요금에서 8900원짜리 부품의 배송비를 9200원으로 조정해 줘."),
 (1,450,"창고 출고에서 416원짜리 제품을 보낼 때만 개당 수수료를 450원으로 바꿔 줘.")]

def make():
    rng=Random(416751)
    _,seen=t.shapes.audit()
    seen.update(map(t.shapes.layout,t.read(t.shapes.PROJECTS)["projects"]))
    projects,cases=[],[]
    for i,(line,(side,target,q,*expected)) in enumerate(zip(DATA.splitlines(),REQUESTS,strict=True)):
        a,b,topic,fn,report,x,y,flag,old=line.split()
        multi=i in (2,4,7,11)
        counts=[2,2]
        counts[side]+=int(multi)
        counts[1-side]+=i%2
        shared=[rng.randrange(1,k) for k in counts]
        p=dict(uid=f"binding137/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=flag,variant=700+i,
               names=[x,y],func=fn,audit=report,old=int(old),rate=i in (2,4,9,13,15),shared=shared)
        stems=["연보라소풍","동백우산","주홍창문"]
        endings=["산정","평가","기초","전달","등록","확인","소계"]
        for _ in range(2000):
            lengths=[[rng.randint(2,7) for _ in range(k)] for k in counts]
            p["branches"]=[[[stems[j]+v for v in endings[:n]] for j,n in enumerate(lib)] for lib in lengths]
            if t.shapes.layout(p) not in seen and lengths[0]!=lengths[1]:break
        else:raise ValueError("no fresh layout")
        seen.add(t.shapes.layout(p))
        projects.append(p)
        group="open" if i<8 else "located" if i<10 else "ask"
        reason="item" if i<6 else "plain" if i<8 else "named" if i<10 else "mismatch" if i<12 else "foreign"
        allowed=[j for j in range(counts[side]) if j!=shared[side]]
        item=dict(group=group,reason=reason,steps=[dict(request=q)],role=side,new=target,
                  side=side if group!="ask" else None,allow=allowed if group!="ask" else [])
        if expected:item["expected"],=expected
        cases.append(item)
    return projects,cases
