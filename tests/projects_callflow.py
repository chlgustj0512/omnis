"""Generate project-only inputs before creating task descriptions."""
from trial_callflow import *
from time import perf_counter
PIN="dcfbaaac82f7eade1f2495c01d630256709410dd07bb865db32e4fb8668f4dfe"

DATA=[
("ledger","bound","달무리 해무리","시내배차금액 교외배차금액","운임산정","대 원","출동비 운행비 보전금",[72,72,31]),
("chain","bound","화단 꽃길","모종주문액 화분주문액","거래금","개 원","포장비 재료비 환급금",[33,33,7]),
("nested","plain","넝쿨 이삭","창고임대료 냉장임대료","보관비용","일 원","준비비 이용비 반환금",[46,46,14]),
("two","plain","연못 호수","송어양식비 장어양식비","누적액","마리 원","입장비 먹잇값 반환금",[81,81,13]),
("locals","bound","아치 지붕","외벽도장비 실내도장비","도료견적","통 원","착수금 원료비 감면금",[67,21,21]),
("curve","bound","톱니 받침","합판가공비 철망가공비","공임산정","자 원","장비비 길이값 보조금",[13,13,9]),
("ledger","plain","백합 매화","봄철대관료 가을대관료","대관금","시간 원","예약금 시간값 공제금",[32,14,14]),
("dual","bound","박하 후추","청차청구액 홍차청구액","발송금","봉 원","취급비 상품값 감면금",[18,29,29]),
("locals","plain","풀빛 솔빛","엽서인쇄비 전단인쇄비","발주금","장 원","편집비 지면값 감면금",[22,22,22]),
("chain","plain","오목 볼록","악기수선료 가구수선료","복원액","건 원","출장비 수리비 감면금",[58,58,8]),
("square","bound","마루 토방","카펫재단비 유리재단비","재단금","폭 원","세팅비 치수값 감액금",[16,43,43]),
("nested","bound","푸름 고요","노선대여료 순환대여료","소요액","대 원","인계비 임차료 반납금",[39,39,39]),
("chain","bound","물방울 불씨","평일사물함비 주말사물함비","열쇠비","개 원","발급비 대여비 반환금",[55,41,6]),
("ledger","plain","연필 붓끝","단면제본비 양면제본비","편집금","권 원","접수비 용지비 반환금",[37,37,8]),
("ledger","bound","보리 밀밭","직영점납입액 가맹점납입액","공급액","상자 원","검사비 매입액 회수금",[38,38,22]),
("nested","bound","나무 덩굴","동쪽열람비 서쪽열람비","장서비","권 원","발권비 열람료 반납금",[28,28,11]),
("two","plain","은빛 노을","실크염색비 면직염색비","염색료","필 원","운송료 가공비 감면금",[49,49,27])]
def descriptors():
    for i,(shape,state,aliases,roles,fn,units,words,v)in enumerate(DATA):
        q,a=units.split()
        terms={w:dict(kind=k,unit=u)for w,k,u in zip([*words.split(),"기준"],("기본료","단가","할인","기준"),(a,a+"/"+q,a,q),strict=True)}
        if state=="plain":terms={}
        yield dict(uid=f"callflow-pack-{i}",shape=shape,state=state,variant=7+i,roles=roles.split(),names=aliases.split(),
                   func=fn,values=[v,v.copy()],kinds=["fixed","rate","cut"],quantity=q,amount=a,terms=terms,protect=[])
def verify():
    cfg,ps=inspect_projects()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        for i,(p,c)in enumerate(zip(ps,descriptors(),strict=True)):
            home=Path(d)/str(i);build(home,c)
            assert dict(c,files=files(home),creationMs=p["creationMs"],tableBytes=p["tableBytes"])==p
            assert sum(x.stat().st_size for x in home.iterdir()if x.name=="terms.json"or x.suffix==".units")==p["tableBytes"]
def create():
    assert digest(LOCK)==PIN and protocol()==read(LOCK)
    if PROJECTS.exists():return verify()
    assert not SUITE.exists() and not LOG.exists()
    ps=[]
    for i,c in enumerate(descriptors()):
        home=BASE/str(i)
        start=perf_counter()
        if home.exists():
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                q=Path(d)/str(i);build(q,c)
                assert files(q)==files(home)
        else:build(home,c)
        ms=round((perf_counter()-start)*1000,3)
        size=sum(x.stat().st_size for x in home.iterdir()if x.name=="terms.json"or x.suffix==".units")
        ps.append(dict(c,files=files(home),creationMs=ms,tableBytes=size))
    sealed(PROJECTS,dict(protocol=PIN,builder=digest(Path(__file__)),projects=ps))
    inspect_projects()
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    create();print("PASS projects",digest(PROJECTS))
