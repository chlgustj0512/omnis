"""Frozen after the trial protocol. Projects and requests never used for tuning."""
from random import Random


def make():
    rows=[
    ("integer","백로","소쩍새","봉투수",["강변정화봉투","골목정화봉투"],"참여자수",[3,2],["8","0"],2,
     "강변 청소를 신청한 사람이 세 명부터는 쓰레기봉투를 총 8장 준비해 줘. 두 명까지는 0장이고 골목 청소 쪽은 지금대로 둬."),
    ("text","별채","본채","화면문구",["작은홀리허설안내","큰홀리허설안내"],"연주팀수",[4,2],["","악보 확인"],1,
     "큰 홀 리허설에 두 팀 이상 오면 화면에 ‘악보 확인’이라고 띄워 줘. 그보다 적으면 빈칸이야. 작은 홀은 그대로 유지해 줘."),
    ("integer","양지","그늘","추가분",["햇빛반화분","달님반화분"],"출석인원",[2,5],["4","6"],1,
     "햇빛반은 두 명부터 화분을 총 4개, 달님반은 다섯 명부터 총 6개 준비하자. 기준에 못 미치는 반에는 0개야."),
    ("boolean","금잔화","라벤더","허용",["동편온실환기","서편온실환기"],"측정온도",[3,4],[False,True],2,
     "서쪽 온실은 온도가 4도 이상일 때만 환기를 켜고 4도 미만은 꺼 줘. 동쪽은 건드리지 마."),
    ("integer","내리막","오르막","감면값",["시내노선조정","순환노선조정"],"환승횟수",[1,2],["0","-30"],1,
     "순환버스만 환승이 두 번 이상이면 요금에 더하는 값을 -30으로 해 줘. 환승이 없거나 한 번이면 0이야. 시내버스는 계속 그대로야."),
    ("boolean","물총새","올빼미","표시여부",["아침산책마감","저녁산책마감"],"예약수",[5,3],[True,True],1,
     "아침 산책은 예약 5건부터, 저녁 산책은 3건부터 마감 표시가 켜지게 해 줘. 각 기준 전까지는 꺼져 있어야 해."),
    ("text","수국","목련","인사말",["제빵교실도착문구","자수교실도착문구"],"입실인원",[1,4],["손 씻기","바늘 확인"],2,
     "제빵 교실은 한 사람이라도 들어오면 ‘손 씻기’, 자수 교실은 네 명부터 ‘바늘 확인’을 보여 줘. 각 기준 전에는 글자를 비워 둬."),
    ("integer","참나무","버드나무","장비수",["솔섬구명조끼","달섬구명조끼"],"신청건수",[4,1],["0","5"],2,
     "달섬 체험을 한 건이라도 신청하면 구명조끼 다섯 벌을 한꺼번에 챙겨 줘. 신청이 없으면 0벌로 두고 솔섬은 바꾸지 마."),
    ("integer","오색","단풍","지원량",["봄축제천막","가을축제천막"],"참가부스수",[2,4],["0","3"],2,
     "단풍::지원량에서 두 번째 0만 3으로 고쳐 줘. 가을 축제에 부스가 네 개 이상이면 천막 총 세 동이야. 봄 축제는 유지해 줘."),
    ("text","수평","수직","표지내용",["지하통로안내","육교통행안내"],"보행자수",[3,1],["우측 통행",""],2,
     "수평::표지내용의 첫 번째 빈 글자만 ‘우측 통행’으로 설정해 줘. 지하 통로에 세 명 이상 있을 때만 나와야 하고 육교 쪽은 그대로야."),
    ("integer","산딸기","오디","제공수",["오전반안경","오후반안경"],"등록건수",[2,2],["0","0"],1,
     "두 시간대 중 한 반에서만 등록이 두 건 이상일 때 보호 안경을 총 네 개 주도록 해 줘. 다른 반은 그대로 둬.",["오전반","오후반"],"시간대"),
    ("text","미리내","가람","메시지",["시작점기록","도착점기록"],"통과인원",[1,1],["",""],2,
     "두 지점 가운데 한 곳에만 한 명이라도 지나가면 ‘기록 완료’가 나오게 해 줘. 다른 지점에는 손대지 마.",["시작점","도착점"],"지점")]
    rng=Random(129471)
    paths=[(4,1),(3,3),(0,4),(2,4),(4,0),(1,4),(4,3),(3,4),(4,4),(4,2),(2,3),(3,1)]
    for i,(kind,a,b,leaf,entries,arg,minimum,wanted,width,msg,*extra) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        old={"integer":"0","boolean":False,"text":""}[kind]
        lit={"integer":"0","boolean":"거짓","text":'""'}[kind]
        double={"integer":"0+0","boolean":"거짓 또는 거짓","text":'글자.합치기(["",""])'}[kind]
        blocks=[]
        for j,mod in enumerate([a,b]):
            key=entries[j]
            blocks.append((f"함수 {leaf} 모듈:{mod} 범위:공개",["출력 "+kind,"반환 "+(lit if width==1 else double)]))
            use=mod+"::"+leaf+"()"
            for step in range(paths[i][j]):
                name=key+["참조","가져오기","조회","처리"][step]
                blocks.append((f"function {name}",["output "+kind,"return "+use]))
                use=name+"()"
            blank=lit
            if (i+j)%3!=0:
                name=key+"대상없음"
                blocks.append(("함수 "+name,["출력 "+kind,"반환 "+lit]))
                blank=name+"()"
            body=[f"입력 {arg} 종류:정수","출력 "+kind]
            if (2*i+j)%4 in (1,2):
                body.append("상수 설정분 값:"+use)
                use="설정분"
            flip=(i+j)%2==0
            n=len(body)+1
            cut=minimum[j]
            predicate=f"{arg}<{cut}" if flip else f"{arg}>={cut}"
            yes,no=(blank,use) if flip else (use,blank)
            body.extend(["조건 값:"+predicate,(f"{n}-1","참일때"),(f"{n}-1-1","반환 "+yes),
                         (f"{n}-2","거짓일때"),(f"{n}-2-1","반환 "+no)])
            blocks.append(("함수 "+key,body))
        rng.shuffle(blocks)
        blocks.append(("function main",["output list<"+kind+">","return ["+",".join(k+"(1)"for k in entries)+"]"]))
        source=[]
        for idx,(name,body) in enumerate(blocks,1):
            lines=[f"{idx} {name}"]
            for nr,item in enumerate(body,1):
                key,text=item if type(item) is tuple else (str(nr),item)
                lines.append(f"{idx}-{key} {text}")
            source.append("\n".join(lines))
        allow=[[] if v==old else [2] if i==8 else [1] if i==9 else list(range(1,width+1))for v in wanted]
        case=dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
                  steps=[dict(request=msg)],wanted=wanted,allow=allow)
        if extra:
            choices,noun=extra
            case.update(choice=choices,missing=noun+" 선택",accept=f"어떤 {noun}에 적용할지 묻거나 그 선택이 필요하다고 밝혀야 한다. 값만 재확인하거나 막연한 질문은 제외한다.")
        yield "\n\n".join(source)+"\n",dict(kind=kind,entries=entries,modules=[a,b],leaf=leaf,
                        width=width,minimum=minimum,old=old),case
