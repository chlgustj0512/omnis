"""New requests assembled after the protocol and implementation were sealed."""
from trial_segments import BASE,LOCK,SUITE,LOG,digest,files,materialize,inspect_suite,Path,sys,sealed
PIN="2e41d7589336390d82fccbf79f221927e4d62b01a396b9dba528d8432dad2bbc"
# First two positions are normalized integer boundaries. Remaining literal
# positions follow the low, middle and high formulas, two literals each.
CASES=[
("open","평일에 자전거를 6시간 이상 15시간 미만 빌리는 손님은 기본료만 37원에서 44원으로 올려 줘.",
 ["솔길","숲속"],["휴일자전거요금","평일자전거요금"],"대여정산",[6,15,45,37,37,37,32,37],["rate","fixed","cut"],1,[4],44),
("open","아동 입장권은 14장부터 29장까지 단가가 61원이야. 여기만 8원 내려 줘.",
 ["흰구름","단비"],["아동매표액","성인매표액"],"매표합",[14,30,82,11,61,61,16,48],["rate","rate","fixed"],0,[4],53),
("open","서쪽 전시장에 물건을 34개 이상 맡기면 총액에서 한 번 빼 주는 장려금을 43원에서 57원으로 바꿔 주세요.",
 ["하늬","고니"],["서쪽전시료","동쪽전시료"],"전시비용",[12,34,43,20,35,43,43,43],["fixed","rate","cut"],0,[7],57),
("open","합창 공연에서 8명 미만일 때 인원수와 무관하게 한 번씩 더 받는 대관비를 58원에서 49원으로 낮춰 줘.",
 ["석류","포도"],["연극공연수입","합창공연수입"],"좌석정산",[8,26,58,58,36,13,26,58],["rate","cut","fixed"],1,[3],49),
("open","무광 사진을 19장 이상 42장 미만 뽑을 때 사진 수에 곱하는 인화비를 39원에서 31원으로 바꿔 줘.",
 ["백조","물새"],["유광사진가격","무광사진가격"],"사진청구",[19,42,56,39,39,39,18,23],["rate","fixed","fixed"],1,[5],31),
("open","아이스티는 두 번째 대량 기준을 52잔에서 48잔으로 바꿔 줘.",
 ["정류장","소풍"],["아이스티계산","레몬차계산"],"카페금액",[20,52,15,6,11,12,8,13],["fixed","rate","cut"],0,[1],48),
("open","주니어 조의 11회 이상 21회 미만 완주 구간에서 23점짜리 보너스를 두 번 더하는데 둘 중 아무 하나만 28점으로 올려 줘.",
 ["모닥불","샛별"],["시니어완주합","주니어완주합"],"완주집계",[11,21,4,23,23,23,2,23],["fixed","sum","rate"],1,[4,5],28),
("open","골판지 주문은 10상자까지, 몇 상자든 한 주문에 한 번 붙는 포장비를 66원에서 73원으로 올려 줘.",
 ["새잎","갈대"],["골판지판매액","알루미늄판매액"],"자재대금",[11,51,66,66,51,28,44,66],["fixed","rate","cut"],0,[2],73),
("open","남쪽 작업장에서 24개 초과 40개 이하일 때 공제액을 32원에서 41원으로 조정해 줘.",
 ["다래","망고"],["남쪽작업비","북쪽작업비"],"작업계산",[25,41,45,32,32,32,32,8],["rate","cut","shift"],0,[5],41),
("open","출근 시간 셔틀은 16명 미만이면 승객 수에 곱하는 운임이 지금 73원이야. 이 구간에서만 9원만큼 더 받아 줘.",
 ["유자","자몽"],["퇴근셔틀운임","출근셔틀운임"],"운행비용",[16,45,73,73,12,62,51,73],["rate","fixed","cut"],1,[2],82),
("located","모래성::수집액에서 9건부터 18건까지 기본 요금을 31원에서 38원으로 올려 줘.",
 ["모래성","태양"],["방문수집비","우편수집비"],"수집액",[9,19,9,31,31,31,13,21],["shift","rate","fixed"],0,[5],38),
("located","자전::집계표에서 31회 이상이면 매번 합계에서 한 차례만 빼던 감면액을 46점에서 55점으로 바꿔 줘.",
 ["공전","자전"],["단체체험합","가족체험합"],"집계표",[13,31,46,8,46,20,46,46],["fixed","rate","cut"],1,[7],55),
("ask","두 마켓 중 한 곳에서만 13개 미만 상품의 기본료를 24원에서 26원으로 변경해 줘. 어느 곳일지는 아직 못 정했어.",
 ["미루","까치"],["일요일마켓매출","토요일마켓매출"],"행사판매",[13,24,24,24,8,6,12,4],["rate","fixed","cut"],None,[],None),
("ask","한옥 숙박은 4박 이상 10박 미만이면 기본료랑 단가가 모두 53원이네. 둘 중 하나를 59원으로 올려 줘.",
 ["오솔","섬길"],["호텔숙박료","한옥숙박료"],"체류비",[4,10,21,3,53,53,41,53],["rate","fixed","cut"],None,[],None),
("ask","벚꽃 묘목 27그루 이상 주문의 할인액이 지금 67원이야. 조금 더 올려 줘.",
 ["소리","별빛"],["벚꽃묘목값","매화묘목값"],"묘목주문",[14,27,67,5,62,3,67,67],["rate","fixed","cut"],None,[],None)]
def records():
    for i,(group,request,aliases,uses,fn,values,kinds,side,allow,new)in enumerate(CASES):
        yield dict(uid=f"segment-holdout-{i}",group=group,request=request,names=aliases,roles=uses,func=fn,
                 values=[values,values.copy()],variant=i,kinds=kinds,side=side,allow=allow,new=new)
def prepare():
    assert digest(LOCK)==PIN
    if not SUITE.exists():
        assert not LOG.exists()
        cases=[]
        for i,c in enumerate(records()):
            p=BASE/str(i)
            if not p.exists():materialize(p,c)
            cases.append(dict(c,files=files(p)))
        sealed(SUITE,dict(protocol=PIN,builder=digest(Path(__file__)),cases=cases))
    _,cases=inspect_suite()
    assert [dict(c,files=files(BASE/str(i)))for i,c in enumerate(records())]==cases
    print("PASS",digest(SUITE),len(cases))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
