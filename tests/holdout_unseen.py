"""Construct once after protocol lock. This set is spent after the first paired run."""
from trial_unseen import BASE,LOCK,SUITE,LOG,fixture,files,sealed,digest,audit,read,wire,Path,BEFORE,json
from unseen_edit import checked,inputs
PIN="32c65e7948b7c4a7b99904af7ebcc1897d15fa1ec2412ac6a0449e7a7edee06d"
# group, request, local aliases (package order), public consumers, function,
# twin values, permitted provider, permissible one-based positions, required difference.
CASES=[
 ("open","시립 수영장 어린이 입장료 중 3500원만 3200원으로 내려 줘. 성인 요금은 유지해.",
  ["솔","강"],["성인요금표","어린이요금표"],"단가",[2300,3500,4800],1,[2],-300),
 ("open","도서관 평일 대출 한도에서 6권으로 돼 있는 걸 8권으로 올려 줘. 주말은 놔두고.",
  ["동관","별관"],["평일대출설정","주말대출설정"],"상한",[6,9,14,2],0,[1],2),
 ("open","야간 버스에서 42분 간격인 구간만 35분으로 바꿔. 낮 시간대는 건드리지 마.",
  ["달빛","노을"],["주간배차간격","야간배차간격"],"운행표",[16,24,28,42],1,[4],-7),
 ("open","공방의 초급반만 11명 받던 회차에 세 명 더 받을 수 있게 해 줘.",
  ["나루","온새미"],["초급접수인원","고급접수인원"],"정원",[7,11,8],0,[2],3),
 ("open","실내 공연 예약분 중 126석으로 잡은 회차를 120석으로 낮춰 줘. 야외는 그대로.",
  ["다온","초록"],["실내좌석배정","야외좌석배정"],"물량",[90,96,126,102,96],0,[3],-6),
 ("open","박물관 상설 전시 쪽에 70분짜리 해설이 있지? 그것만 55분으로 줄여 줘.",
  ["하늘","까치"],["기획전해설시간","상설전해설시간"],"길이",[45,70,30,45],1,[2],-15),
 ("open","한식 코너만 고쳐 줘. 540인분 잡은 메뉴에서 스무 명분 빼 줘. 양식은 지금 그대로 둬.",
  ["아침","정오"],["양식조리계획","한식조리계획"],"준비량",[540,320,280],1,[1],-20),
 ("open","연습 경기 보너스를 바꿔 줘. 65점을 주는 구간에만 80점을 주면 돼. 공식전은 유지해.",
  ["남쪽","북쪽"],["연습경기보상","공식경기보상"],"점수표",[20,30,50,65,100],0,[4],15),
 ("open","기차역 보관함 중 소형만 전체 수량을 4개 늘려 줘. 어느 구역이든 한 군데에만 추가하면 돼.",
  ["우물","산길"],["대형보관함구성","소형보관함구성"],"구역별대수",[21,17,39],1,[1,2,3],4),
 ("open","북부 지점만 배송 차량 한 대를 줄여 줘. 어떤 노선이든 한 곳에서만 빼고 남부는 그대로 둬.",
  ["파랑","자주"],["북부배차대수","남부배차대수"],"노선표",[15,10,22,19],0,[1,2,3,4],-1),
 ("located","이슬::회차별한도 두 번째 칸의 58을 63으로 고쳐 줘.",
  ["이슬","햇살"],["오전예약인원","오후예약인원"],"회차별한도",[41,58,58],0,[2],5),
 ("located","꽃길::공급량에서 맨 끝 745만 710으로 수정해 줘.",
  ["모래","꽃길"],["시내생수배분","교외생수배분"],"공급량",[745,850,900,745],1,[4],-35),
 ("ask","체험 프로그램에서 26명으로 돼 있는 회차를 23명으로 줄이고 싶어. 두 반 중 한 반만 바꿀 거야.",
  ["온도","습도"],["과학반모집인원","음악반모집인원"],"신청표",[30,26,16],None,[],None),
 ("ask","캠핑장 전기 사용료 1800원인 것 한 군데만 2000원으로 바꿔 줘.",
  ["수풀","가람"],["산쪽전기요금","강쪽전기요금"],"비용표",[1600,1800,2500],None,[],None)
]
def build():
    assert digest(LOCK)==PIN and not LOG.exists() and not SUITE.exists()
    rows=[]
    for i,(group,request,names,roles,func,nums,side,allow,delta)in enumerate(CASES):
        p=BASE/str(i);values=[nums.copy(),nums.copy()]
        fixture(p,f"unseen-{i}-{func}",names,roles,func,values)
        # Alternate mixed keyword spellings, iteration order and helper layout.
        src=p/"program.omni"
        code=src.read_text(encoding="utf8")
        if i%2:code=code.replace("출력 ","output ").replace("총계","합산값")
        if i%3:
            code=code.replace("모음:"+roles[0]+"()","모음:SWAP()").replace("모음:"+roles[1]+"()","모음:"+roles[0]+"()").replace("모음:SWAP()","모음:"+roles[1]+"()")
        if i%4==2:
            code=code.replace("3 함수 주함수","3 함수 방문계산")
            code+="4 함수 주함수 모듈:앱 범위:공개\n4-1 출력 정수\n4-2 반환 방문계산()\n"
        src.write_bytes(code.encode())
        for name,expected in zip([*roles,"주함수"],[*values,sum(map(sum,values))]):
            assert json.loads(checked(BEFORE,"go",src,"앱::"+name,*inputs(p)[1:]).stdout)==expected
        rows.append(dict(group=group,request=request,names=names,roles=roles,func=func,values=values,side=side,
                         allow=allow,delta=delta,files=files(p)))
    sealed(SUITE,dict(protocol=PIN,builder=digest(Path(__file__)),cases=rows))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not SUITE.exists():build()
    cfg,rows=audit()
    assert read(SUITE)["builder"]==digest(Path(__file__))
    for v,c in zip(rows,CASES):
        assert wire([v[k] for k in ("group","request","names","roles","func")]+[v["values"][0],v["side"],v["allow"],v["delta"]])==wire(c)
    print("PASS",len(rows),digest(SUITE))
