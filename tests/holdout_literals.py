"""New projects prepared only after the checker, budgets and interfaces were frozen."""
from trial_literals import BASE,LOCK,SUITE,LOG,DEMO,digest,files,materialize,inspect_suite,Path,sys,sealed
PIN="988639f45805f684055871ccd4a97f707388157b6c6a8c6ebdaa2ed3814dcf56"
# Offset 0 is the threshold, 1,2 are the upper formula's terms, 3,4 the lower one's.
CASES=[
 ("open","인쇄소에서 전단지를 30장 이상 뽑을 때만 한 장당 12원 받던 걸 9원으로 내려 줘. 준비비는 그대로야.",
  ["자갈","솔잎"],["전단지출력비","사진출력비"],"작업비",[30,12,12,15,19],["rate","fixed"],0,[1],9),
 ("open","기차역에서 큰 짐을 6시간 이상 맡길 때 붙는 기본료만 40원에서 55원으로 바꿔 줘. 시간당 요금은 유지해.",
  ["산길","나루"],["작은짐보관","큰짐보관"],"보관표",[6,40,40,40,70],["fixed","rate"],1,[1],55),
 ("open","여름 캠프에서 초등학생이 18명 넘게 와야 단체 요금을 적용해 줘. 지금은 18명부터 단체야.",
  ["호두","아몬드"],["중학생참가비","초등학생참가비"],"참가표",[18,23,14,32,8],["rate","rate"],1,[0],19),
 ("open","자전거 수리에서 바퀴를 7개보다 적게 맡길 때 한 개당 공임 28원을 3원 올려 줘. 출장비는 건드리지 마.",
  ["녹차","홍차"],["바퀴교체비","브레이크정비비"],"정비표",[7,18,59,28,28],["fixed","fixed"],0,[4],31),
 ("open","종이컵은 45상자 이상 주문하면 총액에서 16원을 빼고 있어. 빼는 금액만 21원으로 고쳐 줘.",
  ["한강","금강"],["유리컵대금","종이컵대금"],"정산액",[45,16,16,16,7],["cut","rate"],1,[2],21),
 ("open","독서 대회에서 소설을 13권 이상 읽으면 완독 보너스 24점을 두 번 더해. 둘 중 아무 한 번만 30점으로 올려 줘.",
  ["구름단","별무리"],["소설독서점수","시집독서점수"],"수상값",[13,24,24,2,12],["sum","rate"],0,[1,2],30),
 ("open","세탁소 겨울 이불은 9채 미만일 때만 기본 비용을 80원에서 75원으로 조정해 줘. 한 채당 가격은 유지해.",
  ["모시","삼베"],["여름이불청구","겨울이불청구"],"세탁값",[9,80,54,80,80],["rate","rate"],1,[4],75),
 ("open","새벽 배송은 26봉지부터 묶음으로 쳐 줘. 지금 기준은 33봉지야. 다른 배송은 그대로 둬.",
  ["가온","은하"],["새벽배송합계","야간배송합계"],"운임계산",[33,19,5,29,11],["rate","cut"],0,[0],26),
 ("open","기타 교실은 11회 미만일 때 36원 할인해 주는데, 그때 할인액만 6원 줄여 줘.",
  ["모래","이끼"],["기타수강료","피아노수강료"],"교습표",[11,22,36,36,36],["fixed","cut"],0,[4],30),
 ("open","백도 복숭아를 50개 이상 사는 경우 개당 17원을 14원으로 낮춰 줘. 포장비는 그대로 두고.",
  ["수풀","시냇물"],["황도판매금","백도판매금"],"과수원표",[50,17,17,23,17],["fixed","rate"],1,[2],14),
 ("located","종달새::승선액에서 승객 14명 이상일 때 인당 62원을 56원으로 바꿔 줘. 고정 비용은 그대로 둬.",
  ["말똥가리","종달새"],["오전승선료","오후승선료"],"승선액",[14,62,62,85,62],["rate","fixed"],1,[1],56),
 ("located","줄무늬::가산표에서 현재 25판부터 적용하는 상위 구간을 20판부터 적용해 줘.",
  ["줄무늬","물방울"],["협동보너스","개인보너스"],"가산표",[25,6,10,2,8],["rate","rate"],0,[0],20),
 ("ask","온실 중 한 곳에서 모종 44개 이상에 적용하는 개당 금액을 20원에서 18원으로 바꾸고 싶어. 어느 온실인지는 확인 중이야.",
  ["봉선화","장미"],["서쪽온실판매","동쪽온실판매"],"모종값",[44,20,15,26,13],["rate","rate"],None,[],None),
 ("ask","보드게임 카페 회원이면 22시간 이상일 때 기본료와 시간당 요금이 둘 다 51원이네. 그중 하나만 60원으로 바꾸려고 해.",
  ["자두","포도"],["일반카페이용료","회원카페이용료"],"청구금",[22,51,51,91,70],["fixed","rate"],None,[],None),
 ("ask","경차 렌트는 지금 31일 이상이면 장기 요금이야. 적용 일수를 좀 앞당겨 줘. 며칠로 할지는 아직 안 정했어.",
  ["엽서","연필"],["경차렌트요금","승합차렌트요금"],"대여비",[31,32,5,63,12],["rate","fixed"],None,[],None),
 ("ask","꿀떡 한 팩당 37원을 42원으로 바꿔 줘. 두 구간 중 한쪽만 고쳐야 하는데 어느 쪽인지는 기억이 안 나.",
  ["화단","단풍"],["송편주문금액","꿀떡주문금액"],"한과표",[19,37,8,37,12],["rate","rate"],None,[],None)]
def records():
    for i,(g,req,aliases,uses,fn,terms,kinds,side,allow,new)in enumerate(CASES):
        assert req!=DEMO["request"]and uses!=DEMO["roles"]
        yield dict(uid=f"expr-holdout-{i}",group=g,request=req,names=aliases,roles=uses,func=fn,
                   values=[terms,terms.copy()],variant=i,kinds=kinds,side=side,allow=allow,new=new)
def prepare():
    assert digest(LOCK)==PIN
    if not SUITE.exists():
        assert not LOG.exists()
        result=[]
        for i,c in enumerate(records()):
            folder=BASE/str(i)
            materialize(folder,c)
            result.append(dict(c,files=files(folder)))
        sealed(SUITE,dict(protocol=PIN,builder=digest(Path(__file__)),cases=result))
    _,cases=inspect_suite()
    assert [dict(c,files=files(BASE/str(i)))for i,c in enumerate(records())]==cases
    print("PASS",len(cases),digest(SUITE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
