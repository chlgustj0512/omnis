"""Written after the unseen packages were generated and sealed."""
from pathlib import Path
import trial_repeat as t

REQUESTS=[
 (0,240,"연습 참가에만 주는 추가 점수를 인당 216점에서 240점으로 올려 줘."),
 (1,3200,"일일 보관 시 한 번 붙는 전용 요금 한 항목을 3200원으로 내려 줘."),
 (1,185,"종이 분류 한 킬로마다 붙는 전용 보상 중 하나를 173원에서 185원으로 조정해 줘."),
 (0,1320,"방문 발급을 신청하면 한 번 받는 추가 수수료를 1320원으로 낮춰 줘."),
 (1,4500,"처음 설치할 때만 내는 요금 한 항목을 4820원에서 4500원으로 깎아 줘. 무선 설치에만 적용해 줘."),
 (0,900,"수강생 한 사람당 추가로 받는 금액을 900원으로 올려 줘. 오전 강좌 전용이야."),
 (1,225,"충전량 한 단위당 더 내는 돈을 237원에서 225원으로 낮춰 줘. 심야 충전에만 쓰이는 부분이야."),
 (0,2100,"한 번 입장할 때마다 더 받는 전용 요금 하나를 2100원으로 올려 줘. 단체 입장이 대상이야."),
 (0,670,"북부 제설은 건드리지 말고 남부 제설에서 구간당 더 주는 점수 한 항목을 670점으로 올려 줘."),
 (1,2800,"장편 출품에 한 번 붙는 3140원짜리 추가 비용을 2800원으로 낮춰 줘. 단편 출품은 그대로 둬."),
 (1,460,"현장 교육 보상은 유지하고 원격 교육의 시간당 추가 보상만 432점에서 460점으로 바꿔 줘."),
 (0,1050,"버스 환승에만 쓰는 정액 요금 한 가지를 1050원으로 낮춰 줘. 열차 환승에는 변화가 없어야 해."),
 (1,5500,"여객 선적 때 한 번 붙는 비용을 밀짚모자::은빛잎새기본값에서 5500원으로 낮춰 줘."),
 (0,395,"검은고양이::이슬구슬기본값에서 실내 촬영 한 장당 점수를 362점에서 395점으로 올려 줘."),
 (0,690,"한글 교정 쪽에서 장당 추가 비용을 솔방울길::온새미로기본값에서 690원으로 바꿔 줘."),
 (1,1100,"자동 반납 때 한 번 받는 점수를 겨울오리::노란지붕기본값에서 985점에서 1100점으로 올려 줘."),
 (None,3650,"등록비에 한 번만 더 받는 요금 하나를 3650원으로 올려 줘. 한 종류의 등록에만 적용할 거야."),
 (None,710,"방문 제출에만 적용되게 나뭇잎새::푸른참새기본값에서 서류 한 장당 734원을 710원으로 낮춰 줘."),
 (None,710,"동쪽 발굴 점수를 710점으로 바꾸자는 얘기는 취소했어. 어느 지역을 바꿀지는 나중에 알려 줄게."),
 (None,275,"요금표를 개정할 때 특급 수선 건당 받는 추가 비용을 275원으로 바꿔 줘. 개정 여부는 아직 미정이야.")]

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
