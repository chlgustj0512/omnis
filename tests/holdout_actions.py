"""Evaluation-only projects. Retire all prompts after the first run."""
from trial_actions import BASE,LOCK,SUITE,LOG,inspect_suite,editor,wire,digest,sealed,files,Path,read
PIN="3e3156fe37b20caea2bf69468b70b6ec70b39803ee773318053dd4730d1703f6"
# Last field is a concrete permitted outcome, not a delta inferred from text at runtime.
CASES=[
 ("open","amount","인쇄소에서 무광 용지만 968장 배정한 주문에 47장을 더 넣어 줘. 유광은 그대로야.",
  ["생강","매실"],["무광용지배정표","유광용지배정표"],"배부",[72,968,124],0,[2],1015),
 ("open","amount","겨울 캠프 간식 중 1203개 준비하던 품목을 186개 줄여 줘. 여름 캠프 건은 그대로 두고.",
  ["두레","두리"],["여름간식예약","겨울간식예약"],"계획량",[1203,634,992,808],1,[1],1017),
 ("open","amount","온실 쪽 가습기가 89초 켜지는 구간에서만 작동 시간을 16초 더 늘려 줘.",
  ["설산","운하"],["창고가습일정","온실가습일정"],"초수",[11,33,42,89],1,[4],105),
 ("open","amount","시범 리그에서 14점을 받는 등급에 감점 19점을 적용해 줘. 음수가 돼도 그대로 두고 정규 리그는 유지해.",
  ["산호","대나무"],["시범등급보상","정규등급보상"],"가중치",[23,14,36],0,[2],-5),
 ("open","amount","새벽 항공편에 배정된 2150kg 화물 한도를 765kg 낮춰 줘. 저녁편은 그대로.",
  ["참새","제비"],["저녁편화물상한","새벽편화물상한"],"허용량",[1700,2400,2150,3150],1,[3],1385),
 ("open","amount","공유 자전거 중 전기형만 전체 대수를 13대 늘려 줘. 어느 정류소든 한 곳에 몰아서 넣어도 돼.",
  ["월계","한솔"],["전기자전거보유","일반자전거보유"],"대여표",[98,37,45,91],0,[1,2,3,4],None),
 ("open","amount","지하 매장의 4096원짜리 상품 하나에만 287원 할인을 적용해 줘. 지상 매장은 손대지 말아 줘.",
  ["청명","소담"],["지하가격목록","지상가격목록"],"판매가",[6170,4180,4096],0,[3],3809),
 ("open","amount","학술 서버 백업 중에 9987MB를 배정한 곳에만 346MB 더 줘. 행정 서버는 건드리지 마.",
  ["감자","고구마"],["행정백업할당","학술백업할당"],"제한표",[9987,5180,1240],1,[1],10333),
 ("open","value","어항에서 냉수종의 알맞은 온도 중 18도만 16도로 정정해 줘. 온수종의 기록은 유지해.",
  ["비취","자갈"],["온수종적온","냉수종적온"],"온도대",[12,18,21],1,[2],16),
 ("open","value","실시간 자막만 고쳐 줘. 950밀리초인 대기 시간을 700밀리초로 바꾸면 돼.",
  ["강물","오름"],["생방송자막지연","녹화자막지연"],"대기표",[950,600,850,1100],0,[1],700),
 ("open","value","올해 장학금 중 82만원인 항목을 97만원으로 수정해 줘. 작년 기록은 남겨 둬.",
  ["풍경","동백"],["올해장학배정","작년장학배정"],"액수",[112,93,82,140],0,[3],97),
 ("open","value","실외 관측기 보정값 8을 마이너스 3으로 바꿔 줘. 실내 쪽은 지금 값 유지해.",
  ["소리","메아리"],["실내측정기보정","실외측정기보정"],"편차표",[47,15,6,8],1,[4],-3),
 ("located","amount","오동::기간표 마지막 117에서 29를 빼 줘.",
  ["단풍","오동"],["장기대관기간","단기대관기간"],"기간표",[117,41,117],1,[3],88),
 ("located","value","노루::차비 첫째 칸에 있는 1520만 1650으로 바꿔 줘.",
  ["노루","담비"],["좌석운임표","일반운임표"],"차비",[1520,830,1520],0,[1],1650),
 ("ask","amount","두 상영관 중 한 곳만 164석짜리 회차에 25석을 추가해 줘.",
  ["안개","구름"],["동쪽상영관좌석","서쪽상영관좌석"],"관람표",[75,164,202],None,[],None),
 ("ask","value","한 반의 숙제 중 43분짜리만 30분으로 줄여 줘. 어느 반인지 빠졌으면 먼저 물어봐.",
  ["방울","느티"],["토요반과제시간","일요반과제시간"],"분량",[43,18,57],None,[],None)
]
def records():
    for i,(group,intent,request,names,roles,func,nums,side,allow,new)in enumerate(CASES):
        delta=None if side is None else 13 if new is None else new-nums[allow[0]-1]
        yield dict(group=group,intent=intent,request=request,names=names,roles=roles,func=func,
                   values=[list(nums),list(nums)],side=side,allow=allow,delta=delta)
def prepare():
    assert digest(LOCK)==PIN
    if not SUITE.exists():
        assert not LOG.exists()
        cases=[]
        for i,c in enumerate(records()):
            p=BASE/str(i)
            editor.fixture(p,f"actions-{i}-{c['func']}",c["names"],c["roles"],c["func"],c["values"],i)
            cases.append(dict(c,files=files(p)))
        sealed(SUITE,dict(protocol=PIN,builder=digest(Path(__file__)),cases=cases))
    cfg,stored=inspect_suite()
    for i,c in enumerate(records()):assert c|{"files":files(BASE/str(i))}==stored[i]
    print("PASS",len(stored),digest(SUITE))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
