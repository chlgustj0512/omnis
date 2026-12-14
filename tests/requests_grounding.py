"""Korean requests written after the new projects. No selection from their results."""
from pathlib import Path
import trial_grounding as t

REQUESTS=[
(1,660,"심야 예매에서 한 사람당 610원 받던 전용 항목을 660원으로 바꿔 줘. 공통 부분은 그대로 둬."),
(0,560,"본관 출입 때 한 번 붙는 전용 비용을 630원에서 560원으로 내려 줘."),
(1,700,"냉동만 상자 하나당 지금보다 50원씩 더 받자. 다른 데서 안 쓰는 650원짜리 하나를 700원으로 올려 줘."),
(0,600,"실내대관의 기본료에서 다른 기능과 공유하지 않는 670원 항목을 600원으로 조정해 줘."),
(0,740,"우편 한 통 보낼 때 일반 등기에만 붙는 690원을 740원으로 바꿔 줘."),
(1,760,"물건 맡길 때 한 번 내는 710원을 760원으로 올리자. 외곽 전용 항목 중 한 곳만 바꿔 줘."),
(1,710,"출력 한 건에 매겨지는 단가가 잘못됐어. 입체 쪽 전용 단가만 730원에서 710원으로 수정해."),
(0,800,"이용료를 확인해 봤는데 오전에만 따로 붙는 고정 비용을 750원에서 800원으로 올려야 해."),
(0,790,"금강은 유지하고 한강에서 자전거 한 대 빌릴 때 붙는 전용 항목 하나만 770원에서 790원으로 올려 줘."),
(1,750,"야간 주차에만 붙는 기본 비용을 790원에서 750원으로 낮춰 줘. 종일은 그대로 두면 돼."),
(1,880,"소형 탁송료는 건드리지 말고 대형에만 들어가는 대당 810원 항목을 880원으로 인상해 줘."),
(0,800,"아동은 그대로 두고 성인 접수에서 한 번 내는 830원짜리 전용 항목 한 곳을 800원으로 내려줘."),
(0,900,"수국::고래값 함수에 적힌 한 건당 850원을 900원으로 수정해 줘."),
(1,820,"대극장 입장 기본 비용 중 대숲::경치값 안의 870원을 820원으로 바꿔 줘."),
(None,920,"배달 한 건에 매기는 890원짜리 전용 항목 중 한 곳만 920원으로 인상하면 돼."),
(None,860,"증명서 발급할 때 한 번 내는 전용 비용 910원을 860원으로 내리자. 한 종류에만 적용해야 해."),
(None,960,"한 쪽 출입구에서만 사람마다 따로 걷는 930원을 960원으로 수정해 줘. 공용 계산은 유지해."),
(None,990,"청소비 중 950원인 고정 항목을 990원으로 변경해 줘. 두 종류 중 한 곳에만 적용하고 싶어.")]

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    cases=[]
    for i,((side,new,request),p) in enumerate(zip(REQUESTS,t.read(t.PROJECTS)["projects"],strict=True)):
        valid=[] if side is None else [j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        reason=("early" if i<4 else "late" if i<8 else "both" if i<12 else "named" if i<14 else "missing")
        cases.append(dict(group="open" if i<12 else "located" if i<14 else "ask",
                          steps=[dict(request=request)],side=side,new=new,allow=valid,reason=reason))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),cases=cases))
