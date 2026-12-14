"""Held-out after the protocol lock. Independent text, programs and allowed edit sets."""
from random import Random

def make():
    rows=[
    ("맑음","담장","잎새","예약글",["창가석식전문구","통로석식전문구"],"예약인원",["창문 열림",""],1,
     "식사 예약이 있을 때 창가석 한 곳만 ‘창문 열림’이라고 안내해 줘. 통로석이랑 예약이 없는 때에는 글을 띄우지 마."),
    ("까치밥","도토리","무지개","예비분",["윗층완충재","아랫층완충재"],"발송상자",["0","6"],2,
     "발송할 상자가 있으면 아랫층 한 곳만 완충재 6개를 챙겨 줘. 상자 수와 관계없이 한 번에 6개야. 윗층과 발송 없는 날은 빼 줘."),
    ("미리내","눈꽃","톱니","응답",["빨간버스탑승안내","파란버스탑승안내"],"예약건수",["","우산 대여"],2,
     "예약이 들어온 파란 버스 한 곳만 ‘우산 대여’라고 표시해 줘. 예약이 없거나 빨간 버스라면 지금처럼 비워 둬."),
    ("오솔길","연못","가랑비","한도",["시집전시대여권","소설전시대여권"],"독자수",["27","0"],1,
     "독자가 오면 시집 전시 한 곳만 대여권을 총 27장 준비해 줘. 소설 전시나 독자가 없을 때는 지급하지 마."),
    ("사월","서리","사슴","도움말",["새벽반연습실공지","낮반연습실공지"],"연습팀수",["복도 대기","마당 대기"],2,
     "두 곳 모두 연습팀이 있는 경우에만 공지를 띄워 줘. 낮반은 ‘마당 대기’, 새벽반은 ‘복도 대기’로 하고 팀이 없으면 빈칸이야."),
    ("고리","일출","차양","보충량",["강변창고비닐팩","산길창고비닐팩"],"접수건수",["0","36"],1,
     "산길 창고 한 곳만 접수가 있으면 비닐팩을 총 36장 비축하게 해 줘. 강변 창고와 접수가 없는 날은 그대로야."),
    ("다람쥐","햇살","참새","주의글",["동편개장문구","서편개장문구"],"입장권수",["계단 주의",""],1,
     "입장권이 팔린 날에 동편 한 곳만 ‘계단 주의’라고 써 줘. 서편이나 한 장도 안 팔린 날엔 표시하지 마."),
    ("구름다리","산들","뿌리","일괄액",["밤빵포장비","쑥빵포장비"],"주문개수",["80","40"],2,
     "주문이 있다면 두 곳 모두 포장비를 받자. 쑥빵은 40원이고 밤빵은 80원이야. 여러 개를 사도 딱 한 번만 받고 주문이 없으면 무료야."),
    ("책갈피","초원","솜털","호출문",["사전접수안내","현장접수안내"],"접수인원",["","번호표 수령"],2,
     "초원::호출문에서 두 번째 빈칸에만 ‘번호표 수령’을 넣어 줘. 현장 접수자가 있는 한 곳만 안내하고 사전 접수나 빈 창구는 건드리지 마."),
    ("달무리","상자","벚잎","추가분",["접영반수건","배영반수건"],"수강인원",["12","0"],2,
     "달무리::추가분의 첫 번째 0만 12로 고쳐 줘. 사람이 온 접영반 한 곳만 수건을 총 12장 준비하고 배영반이나 빈 반은 그대로 둬."),
    ("방울","솔방울","다락","접수글",["연필화반알림","수묵화반알림"],"신청인원",["",""],1,
     "수강 신청이 들어오면 미술반 한 곳만 ‘도구 지참’이라고 알려 줘. 다른 반은 그대로 비워 둬.",["연필화","수묵화"],"미술반"),
    ("서랍","열쇠","밀짚","책정량",["사과밭빈박스","배밭빈박스"],"방문인원",["0","0"],2,
     "방문객이 있는 과수원 한 곳만 빈 박스를 총 22개 준비하고 다른 쪽은 그대로 둬.",["사과밭","배밭"],"과수원"),
    ("단풍잎","수풀","장화","필독문",["유리공방공지","가죽공방공지"],"참석자수",["",""],2,
     "참석자가 있으면 공방 한 곳만 ‘사진 금지’라고 적어 줘. 두 공방에 모두 띄우지는 마.",["유리","가죽"],"공방"),
    ("노을빛","종이배","섬","배분량",["잔디장안전모","모래장안전모"],"이용자수",["0","0"],1,
     "이용자가 있다면 운동장 한 곳만 안전모 31개를 비치하고 나머지는 바꾸지 마.",["잔디장","모래장"],"운동장")]
    depths=[(1,0),(4,1),(0,2),(2,5),(1,1),(2,2),(4,0),(1,5),(0,0),(2,4),(5,0),(2,1),(4,4),(4,5)]
    rng=Random(1462701)
    for i,(a,b,shared,leaf,entries,arg,wanted,width,question,*optional) in enumerate(rows):
        code=[]
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if i%2==0 else "integer"
        old="" if kind=="text" else "0"
        lit='""' if kind=="text" else "0"
        def plus(x,y):return f"글자.합치기([{x},{y}])" if kind=="text" else f"{x}+{y}"
        def wrap(label,expr):
            code.append((label,["출력 "+kind,"반환 "+expr]))
        wrap("함수 공통분 모듈:"+shared+" 범위:공개",lit)
        for side,module in enumerate([a,b]):
            name=entries[side]
            share=shared+"::공통분()"
            wrap(f"function {leaf} module:{module} visibility:public",lit if width==1 else plus(lit,lit))
            value=module+"::"+leaf+"()"
            wait=name+"기존"
            wrap("함수 "+wait,lit)
            idle=wait+"()"
            depth=depths[i][side]
            for k in range(depth%3):
                helper=name+["기본","조회"][k]
                wrap("함수 "+helper,value)
                value=helper+"()"
            if depth//3:
                wrap("함수 "+name+"대기",idle)
                idle=name+"대기()"
            body=[f"입력 {arg} 종류:정수","output "+kind]
            if (side+i//2)%2==0:
                body+=["상수 예정분 값:"+value]
                value="예정분"
            active=plus(value,share) if (i+side)%3 else plus(share,value)
            j=len(body)+1
            test,yes,no=(arg+">0",active,idle) if (i+side)%2 else (arg+"<=0",idle,active)
            body.extend(["조건 값:"+test,(f"{j}-1","참일때"),(f"{j}-1-1","반환 "+yes),
                         (f"{j}-2","거짓일때"),(f"{j}-2-1","반환 "+no)])
            code.append(("함수 "+name,body))
        rng.shuffle(code)
        code.append(("function main",["output list<"+kind+">","return ["+",".join(f+"(1)" for f in entries)+"]"]))
        blocks=[]
        for j,(header,body) in enumerate(code,1):
            lines=[str(j)+" "+header]
            for k,item in enumerate(body,1):
                pos,s=item if isinstance(item,tuple) else (str(k),item)
                lines.append(f"{j}-{pos} {s}")
            blocks.append("\n".join(lines))
        allow=[[] if v==old else [2] if i==8 else [1] if i==9 else list(range(1,width+1)) for v in wanted]
        c=dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
               steps=[dict(request=question)],wanted=wanted,allow=allow)
        if optional:
            choice,noun=optional
            c.update(choice=choice,missing=noun+" 선택",accept=f"어느 {noun}인지 묻거나 적용 대상을 골라야 한다고 짚으면 인정. 선택지 이름은 생략 가능. 이미 지정된 값이나 입력 수량, 막연한 기능만 묻는 질문은 제외.")
        yield "\n\n".join(blocks)+"\n",dict(modules=[a,b],shared=shared,entries=entries,kind=kind,
              old=old,width=width,leaf=leaf),c
