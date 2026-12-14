"""Created after the comparison procedure was sealed. Not imported by the editor."""
from trial_behavior import BASE,LOCK,SUITE,LOG,DEMO,digest,files,materialize,inspect_suite,Path,sys,sealed
PIN="5355aee020e6e793365c5d049715924abf2643b248b94235ae9a77fe97da4716"
# Index 0 selects the threshold. Indices 1,2 and 3,4 select constants from
# the true and false branches respectively, from left to right.
CASES=[
("open","야간 보관을 17시간 이상 맡길 때 기본료만 26원에서 33원으로 올려 줘. 시간당 요금은 유지해.",
 ["월광","햇살"],["야간보관비","주간보관비"],"창고비",[17,26,26,26,32],["rate","fixed"],0,[2],33),
("open","밀키트 주문이 23개 미만이면 개당 단가를 54원에서 47원으로 내려 줘.",
 ["후추","소금"],["도시락금액","밀키트금액"],"주문합",[23,54,31,54,54],["rate","fixed"],1,[4],47),
("open","목요일 세차의 단체 기준을 현재 14대에서 11대로 바꿔 줘.",
 ["바위","하늘"],["화요일세차합","목요일세차합"],"세차액",[14,8,42,13,41],["rate","rate"],1,[0],11),
("open","비누를 16개 이상 사는 경우의 할인액을 38원에서 45원으로 올려 줘.",
 ["호수","광장"],["비누결제액","치약결제액"],"결제식",[16,38,38,38,27],["cut","rate"],0,[2],45),
("open","저녁반 출석 9회 이상이면 가산점 18점을 두 번 주고 있어. 둘 중 아무 하나만 24점으로 바꿔 줘.",
 ["새벽","밤"],["아침반점수","저녁반점수"],"출석표",[9,18,18,28,18],["sum","fixed"],1,[1,2],24),
("open","수채화 엽서를 32장보다 적게 주문할 때는 한 장에 29원을 받고 있어. 이때만 장당 7원 더 받아 줘.",
 ["돌담","숲길"],["수채화인쇄비","연필화인쇄비"],"색인쇄",[32,26,29,29,29],["fixed","rate"],0,[3],36),
("open","지금 소형 짐을 7개까지 부칠 때 붙는 접수비 68원을 52원으로 낮춰 줘. 짐 하나마다 드는 돈은 그대로 둬.",
 ["초록","파랑"],["대형수하물","소형수하물"],"접수비용",[8,68,48,68,68],["rate","fixed"],1,[3],52),
("open","나무 화분을 13개 이상 빌릴 때는 기본 요금이 지금 41원인데 5원만큼 내려 줘.",
 ["운하","정원"],["나무화분대금","유리화분대금"],"대금표",[13,41,41,25,41],["fixed","cut"],0,[1],36),
("located","문어::보관표에서 27일 미만에 붙는 기본료를 72원에서 61원으로 수정해 줘.",
 ["오징어","문어"],["동관창고","서관창고"],"보관표",[27,72,66,72,72],["fixed","rate"],1,[4],61),
("located","배추::박스값의 대량 기준을 36상자에서 40상자로 올려 줘.",
 ["배추","오이"],["겨울채소매출","여름채소매출"],"박스값",[36,42,16,33,18],["fixed","rate"],0,[0],40),
("ask","25명 이상일 때 기본료를 56원에서 62원으로 올려 줘. 두 강좌 중 어느 강좌에 적용할지는 아직 못 정했어.",
 ["물결","모래"],["수영강좌결제","요가강좌결제"],"강좌비",[25,56,56,34,21],["rate","fixed"],None,[],None),
("ask","산악 코스는 지금 18명 이상이면 할인액이 44원이야. 조금 올려 줘. 얼마인지는 나중에 정할게.",
 ["푸른","붉은"],["산악경비","해안경비"],"경비표",[18,44,44,32,44],["cut","rate"],None,[],None),
("ask","도자기 11개 이상 주문은 기본료도 단가도 39원이네. 하나만 51원으로 바꿔 줘. 둘 중 뭘 바꿀지는 미정이야.",
 ["모퉁이","언덕"],["유리공예청구","도자기청구"],"제작비",[11,39,39,55,39],["fixed","rate"],None,[],None)]
def records():
    for i,(group,request,aliases,uses,fn,values,kinds,side,allow,new)in enumerate(CASES):
        yield dict(uid=f"behavior-holdout-{i}",group=group,request=request,names=aliases,roles=uses,func=fn,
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
