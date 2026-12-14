"""Project-only stage, before requests are authored. No answer locations."""
from trial_rebind import BASE,LOCK,PROJECTS,SUITE,LOG,protocol,read,inspect_projects,digest,files,build,sealed,Path,perf_counter
import tempfile
from rebind_fixture import ROOT

PIN="e7454e3f78f3f3c4a9063b243872a70cdf26b0c32005854f6136d1afd836200f"
# shape / binding / libraries / public consumers / internal name / count & output units /
# vocabulary: once, per count, reduction / data
DATA=[
("ledger","bound","정원 서재","온실대여액 강당대여액","공간합","시간 원","정돈비 사용료 환급액",[53,53,15]),
("bands","bound","산호 물결","유리제작비 도예제작비","공예비","개 원","가마비 소성비 지원금",[7,23,22,32,42,42,19,32]),
("ledger","bound","이슬 단풍","배송운임 방문운임","운반합","상자 원","배차비 적재비 장려금",[38,38,38]),
("two","bound","사슴 여우","야간완주점 주간완주점","참가점","회 점","특전 완주점 감점",[14,16,16]),
("bands","bound","천막 능선","바다캠프비 계곡캠프비","숙영합","명 원","대관비 식비 후원비",[10,31,57,57,27,51,24,12]),
("bands","bound","다래 산딸기","홍차포장액 녹차포장액","차포장","봉 원","봉인비 재료비 환급금",[15,43,29,17,34,33,25,14]),
("ledger","plain","포플러 느릅","평면복사비 입체복사비","도면비","장 원","착수비 출력비 우대액",[12,12,3]),
("bands","plain","다락 아침","학기중입장액 방학입장액","관람비","장 원","청소비 발권비 보조액",[4,22,19,19,63,63,30,15]),
("square","bound","자두 모과","철판견적 구리견적","판재비","미터 원","시동비 면적비 회수액",[5,41,10]),
("two","bound","상현 하현","도서발송비 잡지발송비","총청구","권 원","분류비 제본비 복지액",[6,15,31]),
("ledger","missing","바둑 체스","초급강습비 고급강습비","교육합","회 원","교구비 지도비 보상금",[46,71,14]),
("bands","stale","종달새 딱새","춘계신청액 추계신청액","활동비","명 원","준비비 참가비 면제액",[9,36,64,9,39,47,38,19]),
("ledger","bound","가랑비 소나기","중고판매액 신품판매액","매장합","개 원","출고비 진열비 보전금",[22,64,15]),
("bands","bound","파랑 초록","원형임대료 사각임대료","탁자합","대 원","운송비 대여비 감면액",[14,28,50,50,35,35,22,13]),
("ledger","bound","사과 포도","동관시음비 서관시음비","음료합","잔 원","자리비 제조비 부환금",[27,27,3]),
("two","bound","샘물 강물","상류체험비 하류체험비","관찰합","명 원","탐사비 탑승비 격려금",[48,48,48]),
("bands","bound","장갑 목도리","겨울접수액 여름접수액","시즌합","건 원","예약비 접수비 반환금",[16,40,32,7,21,21,14,12])]
def descriptors():
    for i,(shape,state,aliases,roles,fn,units,words,v)in enumerate(DATA):
        q,a=units.split()
        terms={w:dict(kind=k,unit=u)for w,k,u in zip([*words.split(),"기준"],("기본료","단가","할인","기준"),(a,a+"/"+q,a,q),strict=True)}
        if state=="plain":terms={}
        yield dict(uid=f"rebind-pack-{i}",shape=shape,state=state,variant=7+i,roles=roles.split(),names=aliases.split(),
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
