"""Sealed test fixtures for the verbatim request experiment. No import from the editor."""
from random import Random

def make():
    rows=[
    ("먹구름","찻잔","보름날","알림글",["갑판출항문구","선실출항문구"],"탑승인원",["구명조끼 착용",""],2,
     "배가 출발하기 전에 갑판 한 곳만 ‘구명조끼 착용’이라고 띄워 줘. 타는 사람이 있을 때만이야. 빈 배와 선실에는 안내가 없어야 해."),
    ("종소리","달맞이","초승","정산액",["매점반품적립","문구점반품적립"],"반품건수",["0","45"],1,
     "반품이 들어오면 문구점 한 곳만 포인트 45점을 돌려줘. 매점은 그대로 두고, 반품을 안 했으면 포인트가 없어."),
    ("자갈","푸른들","기린","당부",["본관우편알림","별관우편알림"],"우편물수",["","경비실 방문"],1,
     "우편물이 도착했을 때 별관 한 곳만 ‘경비실 방문’ 안내를 받게 하자. 본관이나 우편물이 없는 날은 계속 비워 둬."),
    ("돌고래","별무리","바람꽃","배부량",["갯벌팀목장갑","해변팀목장갑"],"지원자수",["9","0"],2,
     "봉사 인원이 있으면 갯벌팀 한 곳만 목장갑 아홉 켤레, 숫자로 9를 지급해 줘. 해변팀은 건드리지 마. 지원자가 없으면 0이야."),
    ("합창","장미꽃","시월","알림장",["도예수업준비물","목공수업준비물"],"수강생수",["앞치마","보안경"],1,
     "수강생이 있으면 두 곳 모두 준비물을 알려 줘. 목공은 ‘보안경’, 도예는 ‘앞치마’야. 수강생이 없다면 아무것도 띄우지 마."),
    ("왕관","겨울빛","종달새","지급수",["현악부대여보면대","관악부대여보면대"],"대여신청수",["0","14"],2,
     "대여 신청이 있으면 관악부 한 곳만 보면대 14개를 내줘. 현악부는 제외야. 신청이 없으면 한 개도 내주지 마."),
    ("풍경","햇과일","방울새","읽을말",["농구장입장공지","배구장입장공지"],"입장객수",["실내화 필수",""],2,
     "사람이 들어온 농구장 한 곳만 ‘실내화 필수’라고 안내해. 아무도 없으면 공란이야. 배구장은 바꾸지 말자."),
    ("길잡이","북두성","나룻터","할인액",["복사점단체할인","인화점단체할인"],"단체주문수",["30","70"],1,
     "두 곳 모두 단체 주문이 있으면 깎아 줘. 인화점은 70원, 복사점은 30원이야. 단체 주문이 없을 때는 할인하지 마."),
    ("호두과자","한지","아침풀","안내판",["계곡야영지주의문구","숲야영지주의문구"],"텐트수",["화기 금지",""],2,
     "호두과자::안내판 안의 두 빈칸 중 첫 번째만 ‘화기 금지’로 바꿔 줘. 텐트가 있는 계곡 야영지 한 곳만 안내하고 숲이나 빈 야영지는 그대로 둬."),
    ("단밤","매화","둥지","추가분",["호수정비예산","하천정비예산"],"작업건수",["0","85"],2,
     "매화::추가분에서 두 번째 0만 85로 고쳐 줘. 작업이 있는 하천 한 곳만 85원이 더 필요해. 호수나 작업이 없는 경우는 그대로 둬."),
    ("참새","오솔길","돋보기","표시글",["갈대밭산책안내","대나무밭산책안내"],"신청자수",["",""],1,
     "신청자가 있다면 산책 코스 한 곳만 ‘장화 준비’라고 알려 줘. 두 코스 다 안내하면 안 돼.",["갈대밭","대나무밭"],"산책 코스"),
    ("물까치","그네","다락방","증정량",["과학부응원띠","미술부응원띠"],"참가자수",["0","0"],2,
     "참가자가 있는 동아리 한 곳만 응원띠 18개를 더 줘. 다른 동아리는 지금 수량 그대로야.",["과학부","미술부"],"동아리"),
    ("옹달샘","솔잎","금모래","공고",["한옥마을휴일안내","벽화마을휴일안내"],"투숙객수",["",""],2,
     "투숙객이 있으면 마을 한 곳만 ‘휴일 조식 제공’이라고 공지하자. 양쪽에 동시에 띄우지 마.",["한옥","벽화"],"마을"),
    ("아랫목","솜사탕","자작","수량표",["수달관간식","물개관간식"],"관람단수",["0","0"],1,
     "단체 관람이 있을 때 전시관 한 곳만 간식 21개를 준비해 줘. 나머지 전시관은 추가분이 없어.",["수달","물개"],"전시관")]
    rng=Random(145653)
    shapes=[(1,0),(3,2),(0,4),(1,2),(4,4),(0,3),(6,1),(2,4),(4,1),(2,2),(5,0),(4,3),(7,0),(5,1)]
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
        for k,module in enumerate((a,b)):
            emit(f"function {leaf} module:{module} visibility:public",lit if width==1 else plus(lit,lit),(i+k)%2==1)
            special=f"{module}::{leaf}()"
            opt=shapes[i][k]
            if opt&1:
                emit("함수 "+names[k]+"경로",special)
                special=names[k]+"경로()"
            active=plus(special,common) if (i+k)%3 else plus(common,special)
            emit("함수 "+names[k]+"적용",active)
            active=names[k]+"적용()"
            if opt&4:
                emit("함수 "+names[k]+"결과",active,True)
                active=names[k]+"결과()"
            emit("함수 "+names[k]+"초기",lit)
            idle=names[k]+"초기()"
            if opt&2:
                emit("함수 "+names[k]+"대기",idle)
                idle=names[k]+"대기()"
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
