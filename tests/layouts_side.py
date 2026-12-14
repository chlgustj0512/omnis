"""Unseen programs for the frozen 144 protocol. Not imported by the model adapter."""
from random import Random

def make():
    rows=[
    ("종려","유리병","파도끝","표지",["물레방대기문구","염색방대기문구"],"대기팀수",["","앞에서 대기"],2,
     "줄 선 팀이 있으면 공방 한 곳만 ‘앞에서 대기’라고 적어 줘. 염색하러 온 사람들이 볼 안내야. 물레 쪽과 대기 팀이 없을 때는 비워 둬."),
    ("모란꽃","달비","풀잎새","추가량",["동부선대체차량수","서부선대체차량수"],"결행편수",["4","0"],1,
     "결행이 생긴 노선 중 한 곳만 대체 차량을 배정할 거야. 동부선에 4대를 넣고 서부선은 그대로 두자. 결행이 없을 땐 추가 배정하지 마."),
    ("돌계단","연필심","아침빛","알림글",["양봉반관찰안내","새싹반관찰안내"],"참여가족수",["망사 모자",""],1,
     "가족이 신청한 반 한 곳만 ‘망사 모자’라고 안내해 줘. 벌을 보는 양봉반에만 필요해. 새싹반과 신청 가족이 없는 경우는 공란으로 둬."),
    ("만년설","풀벌레","장식장","여분",["모형반보충부품","조립반보충부품"],"누락상자수",["0","12"],2,
     "부품이 빠진 상자가 있으면 조립반 한 곳만 보충 부품 12개를 지급해 줘. 모형반은 건드리지 말고 빠진 상자가 없으면 지급량은 0개야."),
    ("눈길옆","대추차","솔숲길","전달글",["탁본실마감공지","필사실마감공지"],"남은신청수",["종이 챙기기","펜 챙기기"],2,
     "두 곳 모두 남은 신청이 있을 때 마감 공지를 보여 줘. 탁본실에는 ‘종이 챙기기’, 필사실에는 ‘펜 챙기기’라고 표시하고 남은 신청이 없으면 아무것도 쓰지 마."),
    ("파란석","쑥부쟁이","진갈색","배정량",["기악반예비의자","합창반예비의자"],"출석인원",["6","0"],2,
     "출석한 사람이 있으면 음악반 한 곳만 예비 의자 6개를 놓아 줘. 악기를 연주하는 기악반이 대상이야. 합창반이나 아무도 안 왔을 때는 0개로 유지해."),
    ("강물결","보라색","꽃담장","안내말",["자전거길정비문구","산악길정비문구"],"정비구역수",["","우회 바람"],1,
     "정비 중인 구역이 있을 때 산악길 한 곳만 ‘우회 바람’이라고 띄워 줘. 자전거길에는 띄우지 말고 정비할 곳이 없으면 둘 다 비워 줘."),
    ("지평선","돌다리","바닷길","지급분",["북쪽마을분리수거봉투","남쪽마을분리수거봉투"],"청소조수",["13","8"],1,
     "두 곳 모두 청소조가 꾸려지면 분리수거 봉투를 지급하자. 북쪽 마을은 13장, 남쪽 마을은 8장이야. 청소조가 없을 땐 봉투도 주지 마."),
    ("박물관","횃불","금빛잎","표찰",["나비관행사안내","딱정벌레관행사안내"],"관람신청수",["","표본 교실"],2,
     "횃불::표찰의 첫 빈 문자열만 ‘표본 교실’로 바꿔. 관람 신청이 있는 딱정벌레관 한 곳만 안내가 나오도록 해. 다른 쪽과 신청이 없을 때는 바꾸지 마."),
    ("초록길","별가루","날개옷","원단",["등불반여분천","연등반여분천"],"제작팀수",["11","0"],2,
     "초록길::원단의 두 번째 0만 11로 바꿔 줘. 만드는 팀이 있으면 등불반 한 곳만 천이 11장 더 필요해. 만드는 팀이 없을 때와 연등반은 그대로 둬."),
    ("그늘막","두레박","창가쪽","팻말",["용암동굴견학안내","석회동굴견학안내"],"예약단체수",["",""],2,
     "예약한 단체가 있으면 동굴 한 곳만 ‘안전모 수령’이라고 안내해 줘. 둘 다 표시하면 안 돼.",["용암","석회"],"동굴"),
    ("벼루돌","딸기빛","수풀림","지급액",["달리기반훈련비","수영반훈련비"],"훈련일수",["0","0"],1,
     "훈련한 날이 있는 운동반 한 곳만 보조 훈련비 25원을 지급해 줘. 다른 반에는 지급하지 마.",["달리기","수영"],"운동반"),
    ("나뭇결","햇무리","호박돌","다음일",["제본대행사문구","인쇄대행사문구"],"신청인수",["",""],1,
     "행사를 신청한 사람이 있으면 작업대 한 곳만 ‘명찰 받기’라고 적어 줘. 양쪽에 동시에 뜨면 안 돼.",["제본","인쇄"],"작업대"),
    ("청기와","제비꽃","온돌방","예비분",["항구점여분우산","광장점여분우산"],"대여요청수",["0","0"],2,
     "대여 요청이 오면 지점 한 곳만 우산을 7개 더 준비하도록 해 줘. 다른 지점은 추가로 준비하지 마.",["항구","광장"],"지점")]
    rng=Random(144531)
    for i,(a,b,shared,leaf,names,param,wanted,width,q,*optional) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if i%2==0 else "integer"
        lit='""' if kind=="text" else "0"
        old="" if kind=="text" else "0"
        def plus(x,y):return f"글자.합치기([{x},{y}])" if kind=="text" else f"{x}+{y}"
        blocks=[]
        def emit(label,expr,let=False):
            body=[f"output {kind}"]
            if let:body+=["상수 계산분 값:"+expr,"반환 계산분"]
            else:body+=["return "+expr]
            blocks.append((label,body))
        emit(f"함수 기초분 모듈:{shared} 범위:공개",lit)
        common=f"{shared}::기초분()"
        for j in range(i//5):
            fn=f"기본준비{j}"
            emit("함수 "+fn,common)
            common=fn+"()"
        for k,module in enumerate((a,b)):
            emit(f"function {leaf} module:{module} visibility:public",lit if width==1 else plus(lit,lit),(i+k)%2==1)
            special=f"{module}::{leaf}()"
            active=plus(special,common) if (i+k)%3 else plus(common,special)
            emit("함수 "+names[k]+"적용",active)
            active=names[k]+"적용()"
            emit("함수 "+names[k]+"초기",lit)
            idle=names[k]+"초기()"
            for j in range(i%5 if k else 0):
                fn=f"준비이전{j}"
                emit("함수 "+fn,idle)
                idle=fn+"()"
            test,swap=[("0<"+param,False),(param+"<=0",True),(param+">0",False),("0>="+param,True)][(k+i)%4]
            yes,no=(idle,active) if swap else (active,idle)
            blocks.append(("함수 "+names[k],[f"입력 {param} 종류:정수","출력 "+kind,"조건 값:"+test,
                ("3-1","참일때"),("3-1-1","반환 "+yes),("3-2","거짓일때"),("3-2-1","반환 "+no)]))
        rng.shuffle(blocks)
        blocks.append(("function main",["output list<"+kind+">","return ["+",".join(n+"(1)" for n in names)+"]"]))
        code=[]
        for j,(header,body) in enumerate(blocks,1):
            block=[f"{j} {header}"]
            for k,row in enumerate(body,1):
                slot,value=row if type(row)==tuple else (str(k),row)
                block.append(f"{j}-{slot} {value}")
            code.append("\n".join(block))
        allow=[[] if x==old else [1] if i==8 else [2] if i==9 else list(range(1,width+1)) for x in wanted]
        case=dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
                  steps=[dict(request=q)],wanted=wanted,allow=allow)
        if optional:
            options,noun=optional
            case.update(choice=options,missing=noun+" 선택",
                accept=f"어느 {noun}에 적용할지 묻거나 선택 정보가 없음을 설명. 두 후보를 그대로 부르지 않아도 인정. 대상과 무관한 입력 수량이나 이미 정한 변경값만 재질문하면 불인정.")
        yield "\n\n".join(code)+"\n",dict(modules=[a,b],shared=shared,entries=names,
            kind=kind,old=old,width=width,leaf=leaf),case
