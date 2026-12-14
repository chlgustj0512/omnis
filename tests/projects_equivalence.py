"""All-or-none group declarations for every public role. No target or edit in these snapshots."""
from trial_equivalence import *
PIN="fa4c3aa6b628f998cfb08c0a604cbd8c61c6f0ce5e6f0960eb18db30885c7185"
# roles, module aliases, input names, same-named public library function, value,
# shared function, repeated coefficient (if any), declared interchangeable.
DATA=[
("야외요금 강당요금","차풀 모시풀","의자수 사용시간","행사대금",33,True,1,True),
("일반정산 특별정산","물새 물총새","수리수 작업시간","수선총액",71,False,0,True),
("평일가격 휴일가격","오동 향나무","객실수 숙박일수","숙소대금",82,True,3,True),
("낮시간비용 심야비용","얼름 불빛","인원수 탑승시간","수송부담",25,False,2,False),
("서부계산 동부계산","차광막 비늘","패널수 일수","발전량합",52,False,1,False),
("유료점수 무료점수","아침빛 새벽별","정답수 퀴즈수","보상조립",43,True,None,False),
("북항지급 남항지급","거북 가재","선원수 항차수","배분금",75,True,0,True),
("봄철요금 가을철요금","비파 거문고","나무수 인원수","체험대금",42,False,None,False),
("CloudFee LocalFee","Ruby Topaz","device hour","calculate",29,True,2,True),
("긴급요금 보통요금","키위 사과","주소수 상자수","묶음배송",37,False,0,False),
("정규점수 임시점수","흑연 석영","관문수 시도수","기록합산",16,False,1,True),
("주간정산 야간정산","실비 이슬비","구역수 카메라수","정비단가",36,True,None,False),
("가정요금 사업요금","준마 흑마","회선수 사용개월수","연결비",62,False,None,False),
("RetailPrice BulkPrice","Birch Cedar","ticket customer","bundleCost",84,True,0,True),
("도심비용 교외비용","박새 오목눈이","거점수 방문수","경로금액",54,True,None,False),
("보관가격 운송가격","강낭콩 팥알","박스수 주차수","이용액",63,False,3,True),
("민간계산 공공계산","자갈 모래알","면적 건물수","예산계수",67,True,0,True),
("교직원요금 재학생요금","천리향 목화","사물함수 학기수","기간제",89,False,1,False),
("검수비용 창작비용","수정구슬 구리","장면수 영상수","제작경비",74,False,None,False),
("초급비용 고급비용","대나무 들꽃","강좌수 교재수","수업대금",44,True,0,True),
("금요일가격 토요일가격","강풍 산들바람","식사수 테이블수","연회정산",32,False,None,False),
("대량정산 소량정산","연꽃 개구리","파일수 요청수","저장대금",18,True,None,False),
("WesternFee EasternFee","Silver Jade","person visit","entryCost",58,False,3,True)]
def create():
    assert digest(LOCK)==PIN and read(LOCK)==protocol()
    rng=random.Random(1807);ps=[]
    for i,(roles,names,axes,func,n,shared,equal,allow)in enumerate(DATA):
        c=dict(uid="sibling-comparison-102-"+str(i),roles=roles.split(),names=names.split(),axes=axes.split(),
            func=func,amount=n,shared=shared,equal=equal,allow=allow,preferRight=bool(i%2),order=rng.sample(list(range(4)),4))
        p=BASE/str(i)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
            f=Path(w)/"source"
            c["files"]=build(f,c)
            if not p.exists():shutil.copytree(f,p)
            assert signature(p)==c["files"]
        ps.append(c)
    result=dict(protocol=PIN,builder=digest(Path(__file__)),projects=ps)
    if not PROJECTS.exists():assert not SUITE.exists()
    driver.sealed(PROJECTS,result)
    return result
if __name__=="__main__":
    assert __debug__
    print(len(create()["projects"]),digest(PROJECTS))
