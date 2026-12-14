"""Request-only stage. Neither agent sees the oracle or the sealed file names."""
from trial_rebind import PROJECTS,SUITE,LOG,Path,sys,digest,sealed,inspect_suite
PIN="ad7bfa261cc772dd57ec51a9d31fd2928683f51abd093ab262eae213f20827f9"
# Fields after the natural request are for the independent grader only.
CASES=[
("open","온실 쪽 정돈비를 53원에서 60원으로 올려 주세요.",0,[1],60),
("open","도예 수업은 7개부터 22개까지 소성비가 지금 42원인데 36원으로 내려 줘.",1,[4],36),
("open","배송 주문에 붙는 장려금 38원을 45원으로 변경해 줘.",0,[2],45),
("open","주간 코스는 16점짜리 특전을 두 번 주고 있어. 둘 중 하나만 19점으로 올려 줘.",1,[1,2],19),
("open","계곡 캠프에서 10명 미만이면 대관비를 57원에서 64원으로 인상해 줘.",1,[2],64),
("open","녹차 대량 포장 기준을 43봉에서 41봉으로 조정해 줘.",1,[1],41),
("open","평면 도면은 복사할 때 한 장마다 받는 출력비를 12원에서 17원으로 올려 줘.",0,[0],17),
("open","방학 입장권이 4장 이상 22장 미만이면 기본료 63원을 9원만큼 내려 주세요.",1,[5],54),
("open","철판 견적에 들어가는 시동비 41원을 50원으로 바꿔 줘.",0,[1],50),
("open","잡지 쪽 제본비는 6원에서 8원으로 바꿔 주면 돼.",1,[0],8),
("open","초급 강습 교구비가 71원이야. 이걸 68원으로 내려 줘.",0,[1],68),
("open","추계 행사에서 36명 이상일 때 면제액을 19원에서 22원으로 늘려 줘.",1,[7],22),
("located","가랑비::매장합에서 진열비를 22원에서 26원으로 바꿔 줘.",0,[0],26),
("located","초록::탁자합에서 14대 이상 28대 미만인 구간의 운송비를 35원에서 42원으로 올려 줘.",1,[5],42),
("ask","두 시음장 중 한 곳의 자리비만 27원에서 34원으로 올려 줘. 어느 곳일지 아직 못 정했어.",None,[],None),
("ask","상류 체험 48원인 항목 중 하나를 52원으로 조정하려는데 탐사비인지 탑승비인지 확인이 필요해.",None,[],None),
("ask","겨울 신청이 40건 이상이면 반환금을 지금 12원에서 좀 더 올려 줘.",None,[],None)]
def payload():
    assert digest(PROJECTS)==PIN
    return dict(projects=PIN,builder=digest(Path(__file__)),requests=[dict(group=g,request=q,side=s,allow=a,new=n)for g,q,s,a,n in CASES])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    sealed(SUITE,payload())
    cfg,cases=inspect_suite()
    print("PASS suite",len(cases),digest(SUITE))
