"""Created after the comparison procedure was sealed. Not imported by the editor."""
from trial_probes import BASE,LOCK,SUITE,LOG,DEMO,digest,files,materialize,inspect_suite,Path,sys,sealed
PIN="54a91a0920f89ec332aa4a106ce36582e960a25c1add8358e3a0cc05e8f0fb8e"
# Index 0 selects the threshold. Indices 1,2 and 3,4 select constants from
# the true and false branches respectively, from left to right.
CASES=[
("open","오디오북을 12편 이상 대여할 때만 기본 요금 35원을 42원으로 올려 줘. 편당 대여료는 그대로 둬.",
 ["분홍","보라"],["오디오북대여료","전자책대여료"],"대여표",[12,35,35,35,49],["rate","fixed"],0,[2],42),
("open","주말 도예 수업에서 15명 미만인 반만 한 사람당 재료비를 63원에서 56원으로 내려 줘. 가마 사용 기본료는 유지해.",
 ["남산","북산"],["평일수업재료비","주말수업재료비"],"준비금",[15,63,84,63,63],["rate","fixed"],1,[4],56),
("open","창가 좌석은 이제 22석부터 단체로 계산해 줘. 지금은 25석부터야. 복도 쪽은 그대로 두고.",
 ["해솔","늘봄"],["복도좌석요금","창가좌석요금"],"관람표",[25,21,9,32,5],["fixed","rate"],1,[0],22),
("open","딸기잼을 40병 이상 주문하면 합계에서 27원을 깎고 있어. 이 할인액만 32원으로 올려 줘.",
 ["솜","실"],["딸기잼청구금","포도잼청구금"],"납품표",[40,27,27,27,16],["cut","fixed"],0,[2],32),
("open","실내 암벽 등반을 5번 이상 하면 완주 점수 11점을 두 번 더해 주잖아. 둘 중 아무 하나만 16점으로 올려 줘.",
 ["참새","제비"],["야외등반점수","실내등반점수"],"완주표",[5,11,11,11,6],["sum","rate"],1,[1,2],16),
("open","주황 장미를 19송이보다 적게 사면 지금 한 송이에 48원이야. 그 구간에서만 송이당 4원 더 받아 줘. 포장비는 바꾸지 마.",
 ["기린","코끼리"],["주황장미대금","하얀장미대금"],"꽃값",[19,39,48,48,48],["fixed","rate"],0,[3],52),
("located","나비::운송액에서 10상자 이상 보낼 때만 기본료를 50원에서 64원으로 바꿔 줘. 상자당 비용은 그대로야.",
 ["나비","벌"],["산간운송료","도심운송료"],"운송액",[10,50,50,60,50],["fixed","rate"],0,[1],64),
("located","안개::체험값에서 상위 구간 기준을 28명에서 30명으로 바꿔 줘.",
 ["노을","안개"],["오전도자기체험","오후도자기체험"],"체험값",[28,36,18,43,6],["rate","rate"],1,[0],30),
("ask","두 대관실 중 한 군데만 9시간부터 붙는 기본료 34원을 39원으로 올리려고 해. 어느 방인지는 아직 안 정했어.",
 ["비누","수건"],["큰방대관료","작은방대관료"],"대관표",[9,34,23,28,47],["fixed","rate"],None,[],None),
("ask","한라봉은 31개부터 대량 주문으로 처리하고 있어. 대량 기준을 좀 낮춰 줘. 새 기준은 미정이야.",
 ["고래","돌고래"],["천혜향합계","한라봉합계"],"접수액",[31,17,15,22,6],["rate","fixed"],None,[],None)]
def records():
    for i,(group,request,aliases,uses,fn,values,kinds,side,allow,new)in enumerate(CASES):
        yield dict(uid=f"probe-holdout-{i}",group=group,request=request,names=aliases,roles=uses,func=fn,
                 values=[values,values.copy()],variant=i,kinds=kinds,side=side,allow=allow,new=new)
def prepare():
    assert digest(LOCK)==PIN
    if not SUITE.exists():
        assert not LOG.exists()
        cases=[]
        for i,c in enumerate(records()):
            p=BASE/str(i)
            materialize(p,c)
            cases.append(dict(c,files=files(p)))
        sealed(SUITE,dict(protocol=PIN,builder=digest(Path(__file__)),cases=cases))
    _,cases=inspect_suite()
    assert [dict(c,files=files(BASE/str(i)))for i,c in enumerate(records())]==cases
    print("PASS",digest(SUITE),len(cases))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
