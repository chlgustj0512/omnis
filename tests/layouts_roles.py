"""Held-out bundle created after locking protocol 9d6f72456b2a."""
from random import Random

def make():
    rows=[
    ("옹기","서판","새벽별","꼬리말",["한옥해설잔여알림","정원해설잔여알림"],"남은회차",["참가 가능",""],1,
     "해설 회차가 남아 있으면 한옥 쪽 한 곳만 ‘참가 가능’이라고 표시해 줘. 정원 쪽이랑 남은 회차가 없는 경우는 비워 둬."),
    ("홍시","조약돌","모닥불","보충량",["등산모임대여스틱수","걷기모임대여스틱수"],"신청인원",["0","6"],1,
     "신청한 사람이 있을 때 걷기 모임 한 곳만 대여용 스틱을 6개 준비해 줘. 등산 모임이나 신청자가 없는 경우는 계속 0개야."),
    ("종달새","새순","자작나무","안내칸",["작은방추가고지","큰방추가고지"],"예약팀수",["","신발 벗기"],2,
     "예약팀이 있으면 큰 방 한 곳만 ‘신발 벗기’라고 적어 줘. 작은 방과 예약이 하나도 없는 경우에는 아무것도 안 써도 돼."),
    ("느타리","석양","토란","할인액",["전자책묶음할인","종이책묶음할인"],"주문부수",["300","0"],2,
     "주문 수량이 있을 때 전자책 한 곳만 300원 할인해 줘. 종이책은 유지하고 주문하지 않았으면 할인도 없어야 해."),
    ("물안개","시냇물","마당","추가표지",["어린이풀사용표시","성인풀사용표시"],"사용자수",["수영 중",""],2,
     "이용객이 있으면 어린이 수영장 한 곳만 ‘수영 중’ 표지를 띄워 줘. 성인 수영장과 아무도 없을 때는 여전히 빈칸이야."),
    ("등대","나루터","산호","적립분",["텀블러반납적립","유리병반납적립"],"반납수량",["0","50"],1,
     "반납 물품이 있으면 유리병 쪽 한 곳만 50점을 적립해 줘. 텀블러 쪽과 반납이 없는 경우는 0점 그대로야."),
    ("칠판","송이","매듭","꼬리표",["농산물입고표지","수산물입고표지"],"재고수",["햇상품","오늘 어획"],1,
     "재고가 남아 있을 때 두 곳 모두 품목에 표시 문구를 넣어 줘. 농산물에는 ‘햇상품’, 수산물에는 ‘오늘 어획’이야. 공통 문구와 재고가 없을 때는 빈칸으로 유지해."),
    ("이삭","느티","나뭇잎","가산시간",["유아강좌추가분","청소년강좌추가분"],"수강인원",["3","9"],2,
     "수강생이 있을 때 두 곳 모두 수업 시간을 더 줘. 유아 강좌는 3분, 청소년 강좌는 9분으로 부탁해. 공통값과 수강생이 없는 경우는 바꾸지 마."),
    ("어항","물방울","유자","문구조각",["창가석작은글씨","복도석작은글씨"],"빈자리",["","통로 주의"],2,
     "물방울::문구조각에서 첫 번째 빈 문자열 한 곳만 ‘통로 주의’로 바꿔 줘. 두 번째는 계속 비워 둬."),
    ("카누","노을빛","거울","보상분",["초급퍼즐보너스","고급퍼즐보너스"],"완료횟수",["7","0"],2,
     "카누::보상분의 두 번째 0 한 곳만 7로 바꿔 줘. 앞의 숫자는 그대로 두면 돼."),
    ("한지","지붕","해초","알림장",["분수대공사알림","놀이터공사알림"],"작업건수",["",""],1,
     "공사 중인 건수가 있으면 시설 한 곳만 ‘우회하세요’라고 표시하고 싶어. 양쪽 다 바뀌면 안 돼."),
    ("보리밭","모과","수국","지원수",["기악반지원악보","합창반지원악보"],"참가자수",["0","0"],2,
     "참가자가 있으면 동아리 한 곳만 악보를 8장 지원해 줘. 두 동아리에 다 지원하는 건 안 돼."),
    ("약속","열쇠","구름다리","추가항목",["강변주차장입구문구","산책로주차장입구문구"],"주차가능수",["",""],2,
     "주차할 자리가 있으면 두 주차장 중 한 곳만 ‘차량 진입’ 문구를 넣어 줘. 다른 쪽은 공란으로 남겨 줘."),
    ("자두","개나리","강산","보충재고",["식당예비물컵","카페예비물컵"],"손님수",["0","0"],1,
     "손님이 오면 매장 한 곳만 여분의 물컵 10개를 준비하도록 해 줘. 두 매장 모두 바꾸면 안 돼.")]
    rng=Random(209134)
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
            yes,no=(lit,active) if invert else (active,lit)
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
