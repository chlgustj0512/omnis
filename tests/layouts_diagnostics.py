"""Held-out bundle created after locking protocol e8d9cdd27efc."""
from random import Random

def make():
    rows=[
    ("작약","포도알","고목","짧은문구",["탁구장대기안내","배구장대기안내"],"대기팀",["","접수 마감"],1,
     "대기 팀이 생기면 배구장 한 곳만 ‘접수 마감’으로 표시해 줘. 탁구장은 그대로 두고 대기가 없을 때도 비워 둬."),
    ("상자","머루","타래","증정량",["홍차시음티백수","녹차시음티백수"],"방문객",["4","0"],2,
     "시음하는 손님이 있으면 홍차 한 곳만 티백을 4개 더 줘. 녹차는 종전대로, 손님이 없으면 둘 다 0개야."),
    ("문살","양털","여울목","화면글",["실내공연남은좌석안내","야외공연남은좌석안내"],"잔여좌석",["예약 가능",""],2,
     "남은 자리가 있으면 실내 공연 한 곳만 ‘예약 가능’이라고 적어 줘. 야외 공연과 빈자리가 없을 때는 문구를 띄우지 마."),
    ("푸른솔","은하수","나침반","추가배정",["견학버스예비좌석","통근버스예비좌석"],"탑승인원",["0","7"],1,
     "탑승하는 사람이 있으면 통근 버스 한 곳만 예비 좌석을 7석으로 해 줘. 견학 버스나 탑승자가 없는 경우는 여전히 0석이야."),
    ("참새","도토리","강가","안내표",["도자기교실개강안내","목공교실개강안내"],"신청자",["","앞치마 지참"],1,
     "신청자가 있는 목공 교실 한 곳만 ‘앞치마 지참’ 문구를 보여 줘. 도자기 교실과 신청자가 없을 때는 빈칸으로 둬."),
    ("소금꽃","별밤","꽃잎","차감분",["사과상자배송할인","감귤상자배송할인"],"발송상자수",["800","0"],2,
     "발송할 상자가 있을 때 사과 쪽 한 곳만 배송비에서 800원을 빼 줘. 감귤 쪽과 발송이 없을 때는 할인액을 0원으로 둬."),
    ("지평선","풍금","산들바람","추가알림",["서쪽문입장줄표지","동쪽문입장줄표지"],"줄선인원",["왼쪽 대기","오른쪽 대기"],2,
     "입장 줄이 생기면 두 곳 모두 안내해 줘. 서쪽 문은 ‘왼쪽 대기’, 동쪽 문은 ‘오른쪽 대기’야. 줄이 없을 때와 공통 문구는 계속 비워 둬."),
    ("소낙비","버드나무","손거울","연장분",["독서실추가이용시간","연습실추가이용시간"],"이용팀수",["5","15"],1,
     "이용하는 팀이 있으면 두 곳 모두 이용 시간을 연장해 줘. 독서실은 5분, 연습실은 15분씩 더 줘. 이용 팀이 없을 때와 공통 연장 시간은 그대로 0분이야."),
    ("색연필","해돋이","쉼표","표지글",["전시관짐보관안내","공연장짐보관안내"],"보관건수",["번호표 확인",""],2,
     "색연필::표지글의 첫 번째 빈 문자열 한 곳만 ‘번호표 확인’으로 바꿔 줘. 뒤의 빈칸은 건드리지 마."),
    ("손잡이","사랑채","모래성","추가지급",["주말반재료수","평일반재료수"],"등록자수",["0","12"],2,
     "사랑채::추가지급의 두 번째 0 한 곳만 12로 바꿔 줘. 첫 번째 값은 그대로야."),
    ("실타래","모눈","풀잎","비고란",["북쪽산책길낙엽안내","남쪽산책길낙엽안내"],"낙엽더미",["",""],1,
     "낙엽이 쌓이면 산책길 한 곳만 ‘미끄럼 주의’라고 안내해 줘. 양쪽 모두에 표시하면 안 돼."),
    ("소라","빗방울","고깔","보너스",["낱말게임추가점수","숫자게임추가점수"],"정답수",["0","0"],2,
     "맞힌 문제가 있으면 게임 한 곳만 추가 점수를 30점 줘. 두 게임에 다 주면 안 돼."),
    ("나무늘보","박하","사슴","전광판",["중앙서점행사공지","역앞서점행사공지"],"행사수",["",""],2,
     "진행 중인 행사가 있으면 서점 한 곳만 ‘행사 중’이라고 적어 줘. 나머지 지점은 비워 둬."),
    ("보름달","산마루","돛단배","준비분",["배드민턴팀예비라켓","테니스팀예비라켓"],"선수수",["0","0"],1,
     "참가 선수가 있을 때 두 팀 중 한 곳만 여분의 라켓을 3개 준비하게 해 줘. 다른 팀은 여분이 없어야 해.")]
    rng=Random(714307)
    for i,(a,b,shared,leaf,names,param,wanted,width,q) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if not i%2 else "integer"
        old="" if kind=="text" else "0"
        lit='""' if kind=="text" else "0"
        def join(x,y):return f"글자.합치기([{x},{y}])" if kind=="text" else f"{x}+{y}"
        defs=[]
        def add(label,value,bind=False):
            body=["상수 설정값 값:"+value,"반환 설정값"] if bind else ["return "+value]
            defs.append((label,["output "+kind,*body]))
        add(f"함수 공통분 모듈:{shared} 범위:공개",lit)
        common=f"{shared}::공통분()"
        for j in range(i//5):
            ref="공용계산"+str(j)
            add("함수 "+ref,common)
            common=ref+"()"
        for k,module in enumerate((a,b)):
            value=lit if width==1 else join(lit,lit)
            add(f"function {leaf} module:{module} visibility:public",value,(i+k)%3==1)
            private=f"{module}::{leaf}()"
            for j in range(i%5 if k else 0):
                ref="적용분"+str(j)
                add("function "+ref,private)
                private=ref+"()"
            active=join(common,private) if (i+k)%2 else join(private,common)
            if k==1:
                add("함수 표시계산",active)
                active="표시계산()"
            test,invert=[(param+">0",0),(param+"<=0",1),("0<"+param,0),("0>="+param,1)][(i+k)%4]
            idle=lit
            if k==0:
                add("함수 비활성기본값",lit)
                idle="비활성기본값()"
            yes,no=(idle,active) if invert else (active,idle)
            defs.append(("함수 "+names[k],[f"입력 {param} 종류:정수","출력 "+kind,"조건 값:"+test,
                ("3-1","참일때"),("3-1-1","반환 "+yes),("3-2","거짓일때"),("3-2-1","반환 "+no)]))
        rng.shuffle(defs)
        defs.append(("function main",["output list<"+kind+">","return ["+",".join(n+"(1)" for n in names)+"]"]))
        code=[]
        for j,(label,body) in enumerate(defs,1):
            chunk=[f"{j} {label}"]
            for at,item in enumerate(body,1):
                key,line=item if type(item)==tuple else (str(at),item)
                chunk.append(f"{j}-{key} {line}")
            code.append("\n".join(chunk))
        allow=[[] if x==old else [1] if i==8 else [2] if i==9 else list(range(1,width+1)) for x in wanted]
        yield "\n\n".join(code)+"\n",dict(modules=[a,b],shared=shared,entries=names,kind=kind,old=old,width=width,
            leaf=leaf),dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
            steps=[dict(request=q)],wanted=wanted,allow=allow)
