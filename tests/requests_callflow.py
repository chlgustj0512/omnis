"""New instructions. Oracle fields are passed to grading, not the editor."""
from trial_callflow import PROJECTS,SUITE,digest,Path,sealed,inspect_suite
PIN="de2192b25459cc8f18b42c657845aaf6d02a9663d7d24a94b07178d10e583a77"
CASES=[
("open","교외 배차의 출동비를 지금 72원에서 85원으로 올려 줘.",1,[1],85),
("open","모종 주문은 재료비 33원을 37원으로 바꿔 주세요.",0,[0],37),
("open","냉장 보관을 하루 더 할 때마다 붙는 요금을 46원에서 52원으로 올려 줘.",1,[0],52),
("open","송어 쪽에 마릿수와 상관없이 한 번 붙이는 81원을 70원으로 낮춰 줘.",0,[1],70),
("open","실내 도장에 적용되는 감면금을 21원에서 29원으로 조정해 줘.",1,[2],29),
("open","합판 가공할 때 장비비 13원을 15원으로 변경해 줘.",0,[1],15),
("open","가을 대관에서는 총액에서 빼 주는 돈을 14원에서 19원으로 올려 주세요.",1,[2],19),
("open","홍차 취급비는 둘 중 아무 곳이나 한 군데만 29원에서 31원으로 바꿔 줘.",1,[1,2],31),
("open","엽서 인쇄는 장마다 들어가는 값이 22원인데 26원으로 올려 줘.",0,[0],26),
("open","가구 수선의 기본요금을 58원에서 55원으로 내려 줘.",1,[1],55),
("open","카펫 재단할 때 적용하는 감액금 43원을 48원으로 올려 줘.",0,[2],48),
("open","순환 대여 인계비만 기존 39원에서 30원으로 낮춰 줘.",1,[1],30),
("located","물방울::열쇠비에서 대여비 55원을 61원으로 바꿔 줘.",0,[0],61),
("located","붓끝::편집금의 단가를 37원에서 35원으로 바꿔 줘.",1,[0],35),
("ask","검사비를 38원에서 49원으로 변경해 줘.",None,[],None),
("ask","동쪽 열람 쪽 28원을 33원으로 변경해 줘.",None,[],None),
("ask","실크 쪽 기본비 49원을 좀 올려 줘.",None,[],None)]
def payload():
    assert digest(PROJECTS)==PIN
    return dict(projects=PIN,builder=digest(Path(__file__)),requests=[dict(group=g,request=q,side=s,allow=a,new=n)for g,q,s,a,n in CASES])
if __name__=="__main__":
    assert __debug__
    sealed(SUITE,payload())
    cfg,cases=inspect_suite()
    print("PASS",len(cases),digest(SUITE))
